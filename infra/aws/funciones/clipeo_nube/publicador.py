"""
publicador.py — Lambda clipeo-publicador. La dispara el Scheduler a la hora del encargo con
{"id", "version"}; clipeo-api la lanza con {"id", "modo": "recuperar"} si una publicación quedó
a medias (la Lambda murió). CLIP-110: el Scheduler también la dispara con {"id", "modo": "verificar"}
para confirmar un envío largo en un segundo paso.

1. programado → enviando, solo si la versión coincide: una programación vieja o un encargo
   cancelado no publican nada (y dos disparos del mismo encargo no publican dos veces).
2. Baja el video de S3, lee el token de la cuenta de SSM (y lo renueva si hace falta: en remoto el
   token es de AWS, CLIP-110) y publica con el MISMO publicador de la PC (app/publicacion/<plataforma>.py).
   El publish_id se anota apenas la plataforma lo da.
3. Si la Lambda se queda sin tiempo esperando la confirmación, el encargo pasa a 'verificando' y se
   programa una verificación a los 5 min (consulta a la plataforma, nunca reenvía).
4. terminado + resultado (contrato de remoto.py) y borra el video.
5. Si no salió bien, avisa por correo (tema clipeo-alertas, CLIP-112).
"""

import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.publicacion.base import (
    DESCONOCIDO, ENTREGADO, FALLO, NO_SUBIDO, PAUSAR, RECONECTAR, REINTENTABLE, SIN_CONFIRMAR, ErrorEnvio,
)
from clipeo_nube import almacen as a

DURACION = {"facebook": (3, 90)}   # la PC manda duracion_s (aquí no hay ffprobe)
_TIPO_A_RESULTADO = {REINTENTABLE: ("reintentable", None), RECONECTAR: ("devolver", "reconectar"),
                     PAUSAR: ("devolver", "pausar"), SIN_CONFIRMAR: ("sin_confirmar", None)}
_CLASES = {"facebook": "PublicadorFacebook", "tiktok": "PublicadorTikTok", "youtube": "PublicadorYouTube"}
RENUEVAN = ("tiktok", "youtube")          # Facebook: token de Página que no vence
MARGEN_S = 90                             # tiempo que se guarda la Lambda para cerrar ordenadamente
ESPERA_VERIFICACION = timedelta(minutes=5)
MAX_VERIFICACIONES = 6                    # ~30 min; después, sin_confirmar


class _SinTiempo(Exception):
    """La Lambda está por agotar su tiempo: se corta la espera de la confirmación."""


def _credenciales_app(plataforma: str) -> dict:
    datos = a.leer_app(plataforma)
    if not datos:
        raise ValueError(f"el servicio remoto no tiene los secretos de la app de {plataforma} — "
                         "vuelve a pasar la cuenta a remoto desde la PC")
    return {**datos, "redirect_uri": ""}


def _modulo(plataforma: str):
    if plataforma == "facebook":
        from app.publicacion import facebook as modulo
    elif plataforma == "tiktok":
        from app.publicacion import tiktok as modulo
    elif plataforma == "youtube":
        from app.publicacion import youtube as modulo
    else:
        raise ErrorEnvio("error", "plataforma", f"el servicio remoto aún no publica en {plataforma}")
    if plataforma in RENUEVAN:
        # En la Lambda no hay .env: los secretos de la app vienen de SSM (CLIP-110).
        modulo.credenciales = lambda: _credenciales_app(plataforma)
    return modulo


def _publicador(plataforma: str):
    return getattr(_modulo(plataforma), _CLASES[plataforma])()


def _con_limite(modulo, contexto) -> None:
    """Las esperas del publicador (sondeos, reintentos) se cortan si la Lambda está por agotar su tiempo."""
    if contexto is None:
        return

    def dormir(segundos: float) -> None:
        if contexto.get_remaining_time_in_millis() / 1000 - segundos < MARGEN_S:
            raise _SinTiempo()
        time.sleep(segundos)

    modulo._dormir = dormir


def _asegurar_token(plataforma: str, nicho: str, cuenta: dict) -> dict:
    """CLIP-110, dueño único: en remoto el token lo renueva AWS y lo guarda en SSM (conserva el sello de
    conexión, así la copia vieja de la PC no lo pisa). Lanza ErrorEnvio."""
    if plataforma not in RENUEVAN:
        return cuenta
    modulo = _modulo(plataforma)
    if not modulo.necesita_renovar(cuenta):
        return cuenta
    if not cuenta.get("refresh_token"):
        raise ErrorEnvio(RECONECTAR, "sin_token", "La cuenta no tiene permiso de renovación — reconéctala")
    try:
        tokens = modulo.renovar(cuenta["refresh_token"])
    except ValueError as e:   # faltan los secretos de la app
        raise ErrorEnvio(RECONECTAR, "sin_credenciales", str(e)) from e
    nueva = {**cuenta, **tokens}
    a.guardar_cuenta(plataforma, nicho, nueva)
    return nueva


def handler(evento, contexto=None):
    if evento.get("modo") == "recuperar":
        return recuperar(evento["id"])
    if evento.get("modo") == "verificar":
        return verificar(evento["id"])
    return publicar(evento["id"], int(evento["version"]), contexto)


def _terminar(eid: str, resultado: dict, eventos: list) -> None:
    a.actualizar(eid, {"estado": a.TERMINADO, "terminado_en": a.iso(a.ahora()), "eventos": eventos,
                       **{k: resultado.get(k) for k in ("resultado", "mensaje", "codigo", "cuenta", "confirmada_en")}},
                 condicion="#e = :c_env OR #e = :c_vrf", valores={":c_env": a.ENVIANDO, ":c_vrf": a.VERIFICANDO})
    try:
        a.borrar_video(eid)
    except Exception:   # noqa: BLE001 — el ciclo de vida del bucket lo borra igual
        pass
    _avisar(eid, resultado)


def _a_verificar(eid: str, version: int, eventos: list, n: int) -> None:
    """Deja el encargo 'verificando' y programa la verificación número n (CLIP-110)."""
    cuando = a.ahora() + ESPERA_VERIFICACION
    a.actualizar(eid, {"estado": a.VERIFICANDO, "verificaciones": n, "verificar_en": a.iso(cuando),
                       "eventos": eventos},
                 condicion="#e = :c_env OR #e = :c_vrf", valores={":c_env": a.ENVIANDO, ":c_vrf": a.VERIFICANDO})
    a.programar(eid, version, cuando, nombre=f"{eid}-v{n}", entrada={"id": eid, "modo": "verificar"})


_QUE_PASO = {
    "error": "no se publicó (error)",
    "sin_confirmar": "no se sabe si se publicó",
    "devolver": "no se publicó y volvió a la cola",
    "reintentable": "no se publicó por un problema temporal",
}


def _hora_lima(hora: str | None) -> str:
    if not hora:
        return "-"
    lima = timezone(timedelta(hours=-5))   # Lima no tiene horario de verano
    return datetime.fromisoformat(hora).astimezone(lima).strftime("%Y-%m-%d %H:%M")


def _avisar(eid: str, resultado: dict) -> None:
    res = resultado.get("resultado")
    if res not in _QUE_PASO:
        return
    enc = a.leer(eid) or {}
    plataforma, nicho = enc.get("plataforma", "?"), enc.get("nicho", "?")
    lineas = [
        f"{plataforma} · {nicho}: el clip \"{(enc.get('titulo') or '').strip()[:120]}\" {_QUE_PASO[res]}.",
        f"Motivo: {resultado.get('mensaje') or '-'}",
        f"Hora prevista: {_hora_lima(enc.get('hora'))} (Lima) · encargo {eid}",
    ]
    if resultado.get("cuenta") == "reconectar":
        lineas.append("La cuenta necesita reconectarse: hazlo en Publicaciones al prender la PC.")
    elif resultado.get("cuenta") == "pausar":
        lineas.append("La plataforma pidió pausar la cuenta.")
    lineas.append("Al prender la PC, Publicaciones trae el detalle y las acciones.")
    a.avisar(f"Clipeo: {plataforma} · {nicho} — {_QUE_PASO[res]}", "\n".join(lineas))


def publicar(eid: str, version: int, contexto=None) -> dict:
    tomado = a.actualizar(eid, {"estado": a.ENVIANDO, "enviando_desde": a.iso(a.ahora()),
                                "enviada_en": a.iso(a.ahora())},
                          condicion="#e = :c_prog AND #v = :c_ver",
                          valores={":c_prog": a.PROGRAMADO, ":c_ver": version})
    if not tomado:
        return {"publicado": False, "motivo": "el encargo no está programado en esta versión"}
    enc = a.leer(eid)
    eventos: list[dict] = []
    visto = {"publish_id": None}

    def registrar(tipo: str, mensaje: str, detalle: dict | None = None) -> None:
        eventos.append({"tipo": tipo, "mensaje": mensaje, "detalle": detalle})

    def on_publish_id(publish_id: str) -> None:
        visto["publish_id"] = publish_id
        a.actualizar(eid, {"publish_id": publish_id})

    resultado = _ejecutar(enc, registrar, on_publish_id, contexto, visto)
    if resultado["resultado"] == "verificar":
        registrar("verificar", "subido; la confirmación se consulta en 5 min (la Lambda no espera más)")
        _a_verificar(eid, version, eventos, 1)
        return {"publicado": False, "verificando": True}
    _terminar(eid, resultado, eventos)
    return {"publicado": resultado["resultado"] == "en_bandeja"}


def _ejecutar(enc: dict, registrar, on_publish_id, contexto=None, visto: dict | None = None) -> dict:
    plataforma = enc["plataforma"]
    minimo, maximo = DURACION.get(plataforma, (0, 10 ** 6))
    dur = enc.get("duracion_s")
    if dur is not None and not (minimo <= float(dur) <= maximo):
        return {"resultado": "error", "codigo": "duracion",
                "mensaje": f"La plataforma acepta de {minimo} a {maximo} s por API; el clip dura {float(dur):.0f} s"}
    cuenta = a.leer_cuenta(plataforma, enc["nicho"])
    if not cuenta or not cuenta.get("access_token"):
        return {"resultado": "devolver", "cuenta": "reconectar", "codigo": "sin_token",
                "mensaje": "El servicio remoto no tiene el token de la cuenta — reconecta o vuelve a pasarla a remoto"}
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "clip.mp4"
        try:
            a.bajar_video(enc["id"], str(ruta))
        except Exception as e:   # noqa: BLE001
            return {"resultado": "devolver", "codigo": "video_faltante",
                    "mensaje": f"El servicio remoto no tiene el video del clip ({type(e).__name__}) — vuelve a la cola"}
        pub = {"metadatos": enc.get("metadatos"), "texto": enc.get("texto"), "titulo": enc.get("titulo")}
        try:
            cuenta = _asegurar_token(plataforma, enc["nicho"], cuenta)
            _con_limite(_modulo(plataforma), contexto)
            _publicador(plataforma).enviar(ruta, cuenta, pub, on_publish_id, registrar)
        except ErrorEnvio as e:
            res, accion = _TIPO_A_RESULTADO.get(e.tipo, ("error", None))
            return {"resultado": res, "codigo": e.codigo, "mensaje": e.mensaje, "cuenta": accion}
        except _SinTiempo:
            if visto and visto.get("publish_id"):
                return {"resultado": "verificar"}
            return {"resultado": "sin_confirmar", "codigo": "sin_tiempo",
                    "mensaje": "La subida no terminó a tiempo en el servicio remoto — verificá en la plataforma"}
        except Exception as e:   # noqa: BLE001 — algo inesperado DESPUÉS de tomar el encargo: no se sabe si salió
            registrar("error", f"falla inesperada en el servicio remoto: {type(e).__name__}", {"excepcion": str(e)[:300]})
            return {"resultado": "sin_confirmar", "codigo": "excepcion",
                    "mensaje": "Falla inesperada en el servicio remoto — verificá en la plataforma si se publicó"}
    return {"resultado": "en_bandeja", "confirmada_en": a.iso(a.ahora()),
            "mensaje": "Publicado por el servicio remoto"}


def _consultar_plataforma(enc: dict, registrar):
    """Pregunta a la plataforma por un envío ya hecho (nunca reenvía). Devuelve una Recuperacion o None."""
    plataforma = enc["plataforma"]
    try:
        cuenta = _asegurar_token(plataforma, enc["nicho"], a.leer_cuenta(plataforma, enc["nicho"]) or {})
        pub = {"publish_id": enc.get("publish_id"), "subida_completa": True, "sesion_subida": None, "ruta_video": ""}
        return _publicador(plataforma).recuperar(pub, cuenta, registrar)
    except Exception as e:   # noqa: BLE001
        registrar("error", f"no se pudo consultar a la plataforma: {type(e).__name__}", {"excepcion": str(e)[:300]})
        return None


def verificar(eid: str) -> dict:
    """CLIP-110: segundo paso de un envío largo. Consulta a la plataforma; si aún no confirma, reprograma."""
    enc = a.leer(eid)
    if not enc or enc["estado"] != a.VERIFICANDO:
        return {"verificado": False}
    eventos: list[dict] = list(enc.get("eventos") or [])

    def registrar(tipo: str, mensaje: str, detalle: dict | None = None) -> None:
        eventos.append({"tipo": tipo, "mensaje": mensaje, "detalle": detalle})

    n = int(enc.get("verificaciones") or 1)
    rec = _consultar_plataforma(enc, registrar)
    if rec and rec.resultado == ENTREGADO:
        res = {"resultado": "en_bandeja", "confirmada_en": a.iso(a.ahora()), "mensaje": rec.mensaje}
    elif rec and rec.resultado == FALLO:
        res = {"resultado": "error", "codigo": rec.error.codigo if rec.error else "rechazado", "mensaje": rec.mensaje}
    elif rec and rec.resultado == NO_SUBIDO:
        res = {"resultado": "devolver", "codigo": "interrumpido", "mensaje": rec.mensaje}
    elif n < MAX_VERIFICACIONES:
        _a_verificar(eid, int(enc["version"]), eventos, n + 1)
        return {"verificado": False, "verificaciones": n}
    else:
        res = {"resultado": "sin_confirmar", "codigo": "sin_confirmacion",
               "mensaje": f"La plataforma no confirmó tras {n} verificaciones — verificá si se publicó"}
    _terminar(eid, res, eventos)
    return {"verificado": True, "resultado": res["resultado"]}


def recuperar(eid: str) -> dict:
    enc = a.leer(eid)
    if not enc or enc["estado"] != a.ENVIANDO:
        return {"recuperado": False}
    eventos: list[dict] = list(enc.get("eventos") or [])

    def registrar(tipo: str, mensaje: str, detalle: dict | None = None) -> None:
        eventos.append({"tipo": tipo, "mensaje": mensaje, "detalle": detalle})

    rec = _consultar_plataforma(enc, registrar)
    if rec is None or rec.resultado == DESCONOCIDO:
        res = {"resultado": "sin_confirmar", "codigo": "interrumpido",
               "mensaje": (rec.mensaje if rec else "Se interrumpió la publicación remota") + " — verificá en la plataforma"}
    elif rec.resultado == ENTREGADO:
        res = {"resultado": "en_bandeja", "confirmada_en": a.iso(a.ahora()), "mensaje": rec.mensaje}
    elif rec.resultado == NO_SUBIDO:
        res = {"resultado": "devolver", "codigo": "interrumpido", "mensaje": rec.mensaje}
    elif rec.resultado == FALLO:
        res = {"resultado": "error", "codigo": rec.error.codigo if rec.error else "rechazado", "mensaje": rec.mensaje}
    else:
        res = {"resultado": "sin_confirmar", "codigo": "interrumpido", "mensaje": rec.mensaje}
    _terminar(eid, res, eventos)
    return {"recuperado": True, "resultado": res["resultado"]}
