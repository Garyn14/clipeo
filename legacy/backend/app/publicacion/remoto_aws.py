"""
remoto_aws.py — Servicio remoto real en AWS (CLIP-109, publicación delegada etapa 2).

Implementa el contrato de remoto.py invocando la Lambda `clipeo-api` (infra/aws) con la credencial
local de la PC (perfil PUBLICACION_AWS_PERFIL, por defecto `clipeo-pc`: solo puede invocar esa
función). No hay URL pública: el video sube a S3 con una URL firmada que entrega la propia API.

El video se sube una sola vez por encargo (versión 1, o si la API dice que falta); las
reprogramaciones solo cambian la hora. Cualquier problema de red o credenciales es
RemotoNoDisponible: el sincronizador lo reintenta en la próxima revisión.
"""

import hashlib
import json
from pathlib import Path

import requests

from app.publicacion.remoto import EncargoNoModificable, Encargo, EstadoEncargo, RemotoNoDisponible
from core.config_local import ruta_guardada

FUNCION = "clipeo-api"
REGION = "us-east-2"
PERFIL_DEFAULT = "clipeo-pc"
PLATAFORMAS = ("facebook", "tiktok", "youtube")   # CLIP-110: TikTok y YouTube
CAMPOS_TOKEN = ("open_id", "access_token", "access_vence", "refresh_token", "refresh_vence")
# Secretos de la app que el remoto necesita para renovar tokens (Facebook no renueva: token de Página).
SECRETOS_APP = {"tiktok": ("client_key", "client_secret"), "youtube": ("client_id", "client_secret")}
TIMEOUT_SUBIDA = (15, 600)


def _opcion(clave: str, default: str = "") -> str:
    from app.publicacion.simulado import _opcion as opcion
    return opcion(clave, default)


class EjecutorAws:
    nombre = "aws"
    solo_cuentas_simuladas = False
    plataformas = PLATAFORMAS

    def __init__(self, cliente=None):
        self._cliente = cliente
        self._tokens: dict[tuple[str, str], str] = {}   # huella del último token enviado por cuenta
        self._apps: dict[str, str] = {}                  # huella de los secretos de app enviados

    # ── Transporte ───────────────────────────────────────────

    def _lambda(self):
        if self._cliente is None:
            try:
                import boto3
                # CLIP-180: la máquina de AWS llama con su propio rol, por su alias
                perfil = None if _opcion("PUBLICACION_AWS_ALIAS") else _opcion("PUBLICACION_AWS_PERFIL", PERFIL_DEFAULT)
                sesion = boto3.Session(profile_name=perfil, region_name=REGION)
                self._cliente = sesion.client("lambda")
            except Exception as e:   # noqa: BLE001 — perfil inexistente, boto3 faltante...
                raise RemotoNoDisponible(f"sin credencial de AWS ({type(e).__name__})") from e
        return self._cliente

    def _llamar(self, accion: str, **datos) -> dict:
        alias = _opcion("PUBLICACION_AWS_ALIAS")
        extra = {"Qualifier": alias} if alias else {}
        try:
            r = self._lambda().invoke(FunctionName=FUNCION, InvocationType="RequestResponse", **extra,
                                      Payload=json.dumps({"accion": accion, **datos}, ensure_ascii=False).encode())
            cuerpo = json.loads(r["Payload"].read() or b"{}")
        except RemotoNoDisponible:
            raise
        except Exception as e:   # noqa: BLE001 — red, credenciales, permisos
            raise RemotoNoDisponible(f"AWS no respondió ({type(e).__name__})") from e
        if r.get("FunctionError"):
            raise RemotoNoDisponible(f"falla en el servicio remoto: {cuerpo.get('errorType') or r['FunctionError']}")
        return cuerpo

    def _subir(self, encargo: Encargo) -> None:
        ruta = ruta_guardada(encargo.ruta_video)
        if not ruta.exists():
            raise RemotoNoDisponible(f"no existe el archivo del clip: {ruta.name}")
        url = self._llamar("subir", id=encargo.id)["url"]
        try:
            with open(ruta, "rb") as f:
                resp = requests.put(url, data=f, headers={"Content-Type": "video/mp4"}, timeout=TIMEOUT_SUBIDA)
        except requests.RequestException as e:
            raise RemotoNoDisponible(f"la subida del video se cortó ({type(e).__name__})") from e
        if resp.status_code != 200:
            raise RemotoNoDisponible(f"la subida del video respondió HTTP {resp.status_code}")

    # ── Contrato ─────────────────────────────────────────────

    def encargar(self, encargo: Encargo) -> None:
        if encargo.version == 1:
            self._subir(encargo)
        r = self._pedir(encargo)
        if not r.get("ok") and r.get("error") == "video_faltante":
            self._subir(encargo)
            r = self._pedir(encargo)
        if r.get("ok"):
            return
        if r.get("error") == "no_modificable":
            raise EncargoNoModificable(r.get("mensaje") or encargo.id)
        raise RemotoNoDisponible(r.get("mensaje") or r.get("error") or "el servicio remoto rechazó el encargo")

    def _pedir(self, encargo: Encargo) -> dict:
        datos = {k: v for k, v in encargo.__dict__.items() if k != "ruta_video"}
        datos["duracion_s"] = _duracion(str(ruta_guardada(encargo.ruta_video)))
        return self._llamar("encargar", encargo=datos)

    def cancelar(self, encargo_id: str) -> bool:
        return bool(self._llamar("cancelar", id=encargo_id).get("cancelado"))

    def consultar(self, ids: list[str]) -> dict[str, EstadoEncargo]:
        estados = {}
        for i in range(0, len(ids), 100):
            if not ids[i:i + 100]:
                continue
            for e in self._llamar("consultar", ids=ids[i:i + 100]).get("estados") or []:
                estados[e["id"]] = EstadoEncargo(
                    id=e["id"], estado=e["estado"], version=int(e.get("version") or 1),
                    resultado=e.get("resultado"), mensaje=e.get("mensaje") or "", codigo=e.get("codigo"),
                    publish_id=e.get("publish_id"), enviada_en=e.get("enviada_en"),
                    confirmada_en=e.get("confirmada_en"), cuenta=e.get("cuenta"), eventos=e.get("eventos") or [])
        return estados

    def salud(self) -> dict:
        """CLIP-112: {"dlq": n} — disparos que el Scheduler no pudo hacer (mensajes en clipeo-dlq)."""
        r = self._llamar("salud")
        return {"dlq": int(r.get("dlq") or 0)}

    # ── Tokens de la cuenta (SSM, vía la API) ────────────────

    def guardar_cuenta(self, cuenta: dict) -> None:
        """Copia el token de la cuenta al remoto si cambió desde la última vez (reconexiones).
        CLIP-110: va con el sello de la conexión; el remoto solo lo acepta si es más nuevo que el suyo,
        así una copia vieja de la PC nunca pisa un token que el remoto ya renovó."""
        clave = (cuenta["plataforma"], cuenta["nicho"])
        datos = {k: cuenta.get(k) for k in CAMPOS_TOKEN}
        datos["conexion"] = cuenta.get("conectada_en") or cuenta.get("creada")
        huella = hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()
        if self._tokens.get(clave) == huella:
            return
        r = self._llamar("cuenta", plataforma=cuenta["plataforma"], nicho=cuenta["nicho"], datos=datos)
        if not r.get("ok", True):
            raise RemotoNoDisponible(r.get("mensaje") or "AWS no guardó la cuenta")
        self._tokens[clave] = huella

    def borrar_cuenta(self, cuenta: dict) -> None:
        self._llamar("cuenta", plataforma=cuenta["plataforma"], nicho=cuenta["nicho"], datos=None)
        self._tokens.pop((cuenta["plataforma"], cuenta["nicho"]), None)

    def devolver_cuenta(self, cuenta: dict) -> dict | None:
        """CLIP-110/111: trae el token vigente (el remoto pudo renovarlo) y lo borra del remoto."""
        r = self._llamar("devolver_cuenta", plataforma=cuenta["plataforma"], nicho=cuenta["nicho"])
        self._tokens.pop((cuenta["plataforma"], cuenta["nicho"]), None)
        datos = r.get("datos") or None
        return {k: datos[k] for k in CAMPOS_TOKEN if k in datos} if datos else None

    def guardar_app(self, plataforma: str) -> None:
        """Copia al remoto los secretos de la app (para renovar tokens) si cambiaron. Lanza ValueError si
        faltan en Configuración."""
        campos = SECRETOS_APP.get(plataforma)
        if not campos or _opcion("PUBLICACION_AWS_ALIAS"):      # la máquina no los manda: los recibe de AWS
            return
        from app.publicacion import tiktok, youtube
        cred = {"tiktok": tiktok, "youtube": youtube}[plataforma].credenciales()
        datos = {k: cred[k] for k in campos}
        huella = hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()
        if self._apps.get(plataforma) == huella:
            return
        self._llamar("app", plataforma=plataforma, datos=datos)
        self._apps[plataforma] = huella

    def copiar_app(self, plataforma: str) -> None:
        """CLIP-180: todo lo que la máquina necesita para reconectar una cuenta sin la PC. Lo usa el pase."""
        from app.publicacion import facebook, tiktok, youtube
        cred = {"tiktok": tiktok, "youtube": youtube, "facebook": facebook}[plataforma].credenciales()
        if plataforma != "tiktok":      # la dirección de vuelta de estas es la de esta PC
            cred.pop("redirect_uri", None)
        r = self._llamar("app", plataforma=plataforma, datos=cred)
        if not r.get("ok"):
            raise RemotoNoDisponible(r.get("mensaje") or "AWS no guardó los datos de la app")


def sincronizar_directos(objetivos: list[dict], cliente=None, config: dict | None = None) -> int:
    """CLIP-118: manda a AWS las cuentas de directo activas que vigila clipeo-vigia; el envío también es el latido de
    "PC encendida" (mientras llegue, la nube no avisa: el vigilante de la PC graba solo). Devuelve cuántas quedaron.
    Lanza RemotoNoDisponible si AWS no responde. CLIP-156: `config` = modo y límites de la grabación en la nube."""
    extra = {"config": config} if config else {}
    r = EjecutorAws(cliente)._llamar("directos", objetivos=objetivos, **extra)
    if not r.get("ok"):
        raise RemotoNoDisponible(r.get("mensaje") or "el servicio remoto rechazó los objetivos")
    return int(r.get("objetivos") or 0)


def _duracion(ruta: str) -> float | None:
    from app.publicacion.facebook import duracion_s
    return duracion_s(Path(ruta))
