"""
directos_nube.py — CLIP-156: estado compartido de la grabación de directos en AWS (lo usan clipeo-vigia,
clipeo-grabador y clipeo-api).

- **Configuración** (la manda la PC dentro de `/clipeo/directos/objetivos`): modo `auto` | `pc` | `nube` y los límites.
  Sin configuración (PC con una versión anterior) la nube NO graba: solo avisa.
- **Turno** por cuenta (tabla clipeo-encargos, `directo:<plataforma>:<usuario>`): quién graba y hasta cuándo vale. El
  grabador lo renueva cada minuto; si muere, vence solo y el vigía vuelve a grabar. Es lo que impide grabar dos veces.
- **Consumo** (`cuota:...`): segundos por cuenta y día, por cuenta y mes, y segundos y bytes del mes en total. El día y el
  mes son los de Lima.
- **Archivos** en S3: `directos/<captura>/estado.json` y `directos/<captura>/t<parte>_<toma>/<n>.flv`. Una toma es una
  conexión con TikTok; sus pedazos, pegados en orden, son un FLV. La PC los une (captura/unir_flv.py).
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone

from botocore.exceptions import ClientError

from clipeo_nube import almacen as a

LIMA = timezone(timedelta(hours=-5))   # Perú no cambia la hora
MODOS = ("auto", "pc", "nube")
LIMITES_DEFECTO = {"dia_h": 2.0, "mes_h": 20.0, "total_h": 150.0, "total_gb": 80.0}
TURNO_S = 240
PREFIJO = "directos/"
CONSERVAR = timedelta(days=7)   # CLIP-176: lo que además debe traer la máquina de AWS
_CAPTURA = re.compile(r"directo_[\w.-]+_\d{8}_\d{6}")
MOTIVOS_LIMITE = {
    "dia_h": "llegó al límite diario de la cuenta",
    "mes_h": "llegó al límite mensual de la cuenta",
    "total_h": "llegó al límite mensual de horas de todos los clientes",
    "total_gb": "llegó al límite mensual de descarga (GB)",
}


# ── Configuración ────────────────────────────────────────────

def configuracion(datos: dict | None) -> dict:
    """Modo y límites que mandó la PC; sin ellos, modo "pc" (la nube no graba)."""
    c = (datos or {}).get("config") or {}
    modo = c.get("modo") if c.get("modo") in MODOS else "pc"
    limites = dict(LIMITES_DEFECTO)
    for k in limites:
        try:
            limites[k] = max(0.0, float(c[k]))
        except (KeyError, TypeError, ValueError):
            pass
    return {"modo": modo, **limites}


def leer_configuracion() -> dict:
    return configuracion(a.leer_json(a.PARAM_OBJETIVOS))


def debe_grabar(modo: str, pc_encendida: bool) -> bool:
    return modo == "nube" or (modo == "auto" and not pc_encendida)


# ── Turno por cuenta ─────────────────────────────────────────

def clave_turno(plataforma: str, usuario: str) -> str:
    return f"directo:{plataforma}:{usuario}"


def tomar_turno(plataforma: str, usuario: str, captura: str) -> bool:
    ahora = a.ahora()
    return a.actualizar(
        clave_turno(plataforma, usuario),
        {"captura": captura, "vence": a.iso(ahora + timedelta(seconds=TURNO_S))},
        condicion="attribute_not_exists(vence) OR vence < :c_ahora", valores={":c_ahora": a.iso(ahora)})


def renovar_turno(plataforma: str, usuario: str, captura: str) -> bool:
    return a.actualizar(clave_turno(plataforma, usuario),
                        {"vence": a.iso(a.ahora() + timedelta(seconds=TURNO_S))},
                        condicion="captura = :c_cap", valores={":c_cap": captura})


def soltar_turno(plataforma: str, usuario: str, captura: str) -> None:
    a.actualizar(clave_turno(plataforma, usuario), {"captura": None, "vence": None},
                 condicion="captura = :c_cap", valores={":c_cap": captura})


def turno_vigente(item: dict | None) -> bool:
    return bool(item and item.get("captura") and (item.get("vence") or "") >= a.iso(a.ahora()))


# ── Consumo ──────────────────────────────────────────────────

def claves_consumo(plataforma: str, usuario: str, momento: datetime | None = None) -> dict:
    t = (momento or a.ahora()).astimezone(LIMA)
    return {"dia": f"cuota:{plataforma}:{usuario}:{t:%Y-%m-%d}", "mes": f"cuota:{plataforma}:{usuario}:{t:%Y-%m}",
            "total": f"cuota:total:{t:%Y-%m}"}


def sumar_consumo(plataforma: str, usuario: str, segundos: int, n_bytes: int) -> None:
    for clave in claves_consumo(plataforma, usuario).values():
        a.sumar(clave, {"segundos": segundos, "bytes": n_bytes})


def limite_alcanzado(plataforma: str, usuario: str, config: dict) -> str | None:
    """El primer límite cumplido (clave de MOTIVOS_LIMITE) o None."""
    claves = claves_consumo(plataforma, usuario)
    items = {it["id"]: it for it in a.leer_varios(list(claves.values()))}
    horas = {k: (items.get(c) or {}).get("segundos", 0) / 3600 for k, c in claves.items()}
    gb = (items.get(claves["total"]) or {}).get("bytes", 0) / 1e9
    for limite, usado in (("dia_h", horas["dia"]), ("mes_h", horas["mes"]), ("total_h", horas["total"]),
                          ("total_gb", gb)):
        if usado >= config[limite]:
            return limite
    return None


def consumo(objetivos: list[dict]) -> dict:
    """Horas usadas hoy y en el mes por cuenta, y el total del mes (para el panel)."""
    por_cuenta = {f"{o['plataforma']}:{o['usuario']}": claves_consumo(o["plataforma"], o["usuario"]) for o in objetivos}
    total = claves_consumo("x", "x")["total"]
    ids = {total} | {c[k] for c in por_cuenta.values() for k in ("dia", "mes")}
    items = {it["id"]: it for it in a.leer_varios(sorted(ids))}

    def horas(clave):
        return round((items.get(clave) or {}).get("segundos", 0) / 3600, 2)
    return {"total_h": horas(total), "total_gb": round((items.get(total) or {}).get("bytes", 0) / 1e9, 2),
            "cuentas": {k: {"dia_h": horas(c["dia"]), "mes_h": horas(c["mes"])} for k, c in por_cuenta.items()}}


# ── Capturas en S3 ───────────────────────────────────────────

def nombre_captura(nicho: str, usuario: str) -> str:
    """Mismo formato que captura/directos.py, en hora de Lima."""
    seguro = re.sub(r"[^\w.-]", "_", usuario)
    return f"directo_{nicho}_{seguro}_{a.ahora().astimezone(LIMA):%Y%m%d_%H%M%S}"


def validar_captura(nombre: str) -> str:
    """Lo que llega de la PC termina en una clave de S3 que se puede borrar: solo nombres de captura."""
    if not isinstance(nombre, str) or not _CAPTURA.fullmatch(nombre):
        raise ValueError("captura inválida")
    return nombre


def _bucket() -> str:
    return os.environ["CLIPEO_BUCKET"]


def guardar_pedazo(captura: str, parte: int, toma: int, n: int, datos: bytes) -> None:
    a.cliente("s3").put_object(Bucket=_bucket(), Key=f"{PREFIJO}{captura}/t{parte:03d}_{toma:02d}/{n:04d}.flv",
                               Body=datos)


def guardar_estado(captura: str, estado: dict) -> None:
    a.cliente("s3").put_object(Bucket=_bucket(), Key=f"{PREFIJO}{captura}/estado.json",
                               Body=json.dumps(estado, ensure_ascii=False).encode())


def leer_estado(captura: str) -> dict | None:
    try:
        r = a.cliente("s3").get_object(Bucket=_bucket(), Key=f"{PREFIJO}{captura}/estado.json")
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise
    return json.loads(r["Body"].read())


def _paginas(**filtro):
    token = None
    while True:
        extra = {"ContinuationToken": token} if token else {}
        r = a.cliente("s3").list_objects_v2(Bucket=_bucket(), **filtro, **extra)
        yield r
        token = r.get("NextContinuationToken")
        if not token:
            return


def capturas() -> list[dict]:
    """Capturas guardadas en S3. Una que dice "grabando" sin turno vigente quedó cortada: "interrumpido"."""
    salida = []
    for pagina in _paginas(Prefix=PREFIJO, Delimiter="/"):
        for p in pagina.get("CommonPrefixes") or []:
            nombre = p["Prefix"][len(PREFIJO):].strip("/")
            estado = leer_estado(nombre)
            if not estado:
                continue
            if estado.get("en_pc"):   # CLIP-176: la PC ya lo tiene; se conserva unos días para la máquina
                if a.iso(a.ahora() - CONSERVAR) > estado["en_pc"]:
                    borrar(nombre)
                continue
            if estado.get("estado") == "grabando":
                turno = a.leer(clave_turno(estado["plataforma"], estado["usuario"]))
                if not (turno_vigente(turno) and turno.get("captura") == nombre):
                    # Pudo terminar entre las dos lecturas: manda lo último escrito.
                    estado = leer_estado(nombre) or estado
                    if estado.get("estado") == "grabando":
                        estado.update(estado="interrumpido", motivo="la grabación en la nube se cortó")
            salida.append({**estado, "captura": nombre})
    return salida


def archivos(captura: str, segundos: int = 3600) -> list[dict]:
    """Pedazos de video en orden, con su URL firmada de descarga."""
    base = f"{PREFIJO}{validar_captura(captura)}/"
    salida = []
    for pagina in _paginas(Prefix=base):
        for o in pagina.get("Contents") or []:
            if o["Key"].endswith(".flv"):
                salida.append({"nombre": o["Key"][len(base):], "bytes": o["Size"],
                               "url": a.cliente("s3").generate_presigned_url(
                                   "get_object", Params={"Bucket": _bucket(), "Key": o["Key"]}, ExpiresIn=segundos)})
    return sorted(salida, key=lambda x: x["nombre"])


def entregar(captura: str, estado: dict) -> int:
    """La PC ya tiene la captura completa: se borra, salvo que también la necesite la máquina de AWS (CLIP-176)."""
    if estado.get("nicho") not in os.environ.get("CLIPEO_NICHOS_MAQUINA", "").split(","):
        return borrar(captura)
    if not estado.get("en_pc"):
        guardar_estado(captura, {**estado, "en_pc": a.iso(a.ahora())})
    return 0


def borrar(captura: str) -> int:
    """Borra una captura que la PC ya tiene completa. El estado va al final: si se corta, se puede repetir."""
    base = f"{PREFIJO}{validar_captura(captura)}/"
    claves = [o["Key"] for pagina in _paginas(Prefix=base) for o in pagina.get("Contents") or []]
    for clave in sorted(claves, key=lambda c: c.endswith("estado.json")):
        a.cliente("s3").delete_object(Bucket=_bucket(), Key=clave)
    return len(claves)
