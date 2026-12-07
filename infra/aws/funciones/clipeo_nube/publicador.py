"""
publicador.py — Lambda clipeo-publicador. La dispara el Scheduler a la hora del encargo con
{"id", "version"}; clipeo-api la lanza con {"id", "modo": "recuperar"} si una publicación quedó
a medias (la Lambda murió).

1. programado → enviando, solo si la versión coincide: una programación vieja o un encargo
   cancelado no publican nada (y dos disparos del mismo encargo no publican dos veces).
2. Baja el video de S3, lee el token de la cuenta de SSM y publica con el MISMO publicador de la
   PC (app/publicacion/facebook.py). El publish_id se anota apenas la plataforma lo da.
3. terminado + resultado (contrato de remoto.py) y borra el video.
4. Si no salió bien, avisa por correo (tema clipeo-alertas, CLIP-112).
"""

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.publicacion.base import (
    DESCONOCIDO, ENTREGADO, FALLO, NO_SUBIDO, PAUSAR, RECONECTAR, REINTENTABLE, SIN_CONFIRMAR, ErrorEnvio,
)
from clipeo_nube import almacen as a

DURACION = {"facebook": (3, 90)}   # la PC manda duracion_s (aquí no hay ffprobe)
_TIPO_A_RESULTADO = {REINTENTABLE: ("reintentable", None), RECONECTAR: ("devolver", "reconectar"),
                     PAUSAR: ("devolver", "pausar"), SIN_CONFIRMAR: ("sin_confirmar", None)}


def _publicador(plataforma: str):
    if plataforma == "facebook":
        from app.publicacion.facebook import PublicadorFacebook
        return PublicadorFacebook()
    raise ErrorEnvio("error", "plataforma", f"el servicio remoto aún no publica en {plataforma}")


def handler(evento, contexto=None):
    if evento.get("modo") == "recuperar":
        return recuperar(evento["id"])
    return publicar(evento["id"], int(evento["version"]))


def _terminar(eid: str, resultado: dict, eventos: list) -> None:
    a.actualizar(eid, {"estado": a.TERMINADO, "terminado_en": a.iso(a.ahora()), "eventos": eventos,
                       **{k: resultado.get(k) for k in ("resultado", "mensaje", "codigo", "cuenta", "confirmada_en")}},
                 condicion="#e = :c_env", valores={":c_env": a.ENVIANDO})
    try:
        a.borrar_video(eid)
    except Exception:   # noqa: BLE001 — el ciclo de vida del bucket lo borra igual
        pass
    _avisar(eid, resultado)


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


def publicar(eid: str, version: int) -> dict:
    tomado = a.actualizar(eid, {"estado": a.ENVIANDO, "enviando_desde": a.iso(a.ahora()),
                                "enviada_en": a.iso(a.ahora())},
                          condicion="#e = :c_prog AND #v = :c_ver",
                          valores={":c_prog": a.PROGRAMADO, ":c_ver": version})
    if not tomado:
        return {"publicado": False, "motivo": "el encargo no está programado en esta versión"}
    enc = a.leer(eid)
    eventos: list[dict] = []

    def registrar(tipo: str, mensaje: str, detalle: dict | None = None) -> None:
        eventos.append({"tipo": tipo, "mensaje": mensaje, "detalle": detalle})

    def on_publish_id(publish_id: str) -> None:
        a.actualizar(eid, {"publish_id": publish_id})

    resultado = _ejecutar(enc, registrar, on_publish_id)
    _terminar(eid, resultado, eventos)
    return {"publicado": resultado["resultado"] == "en_bandeja"}


def _ejecutar(enc: dict, registrar, on_publish_id) -> dict:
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
            _publicador(plataforma).enviar(ruta, cuenta, pub, on_publish_id, registrar)
        except ErrorEnvio as e:
            res, accion = _TIPO_A_RESULTADO.get(e.tipo, ("error", None))
            return {"resultado": res, "codigo": e.codigo, "mensaje": e.mensaje, "cuenta": accion}
        except Exception as e:   # noqa: BLE001 — algo inesperado DESPUÉS de tomar el encargo: no se sabe si salió
            registrar("error", f"falla inesperada en el servicio remoto: {type(e).__name__}", {"excepcion": str(e)[:300]})
            return {"resultado": "sin_confirmar", "codigo": "excepcion",
                    "mensaje": "Falla inesperada en el servicio remoto — verificá en la plataforma si se publicó"}
    return {"resultado": "en_bandeja", "confirmada_en": a.iso(a.ahora()),
            "mensaje": "Publicado por el servicio remoto"}


def recuperar(eid: str) -> dict:
    enc = a.leer(eid)
    if not enc or enc["estado"] != a.ENVIANDO:
        return {"recuperado": False}
    eventos: list[dict] = list(enc.get("eventos") or [])

    def registrar(tipo: str, mensaje: str, detalle: dict | None = None) -> None:
        eventos.append({"tipo": tipo, "mensaje": mensaje, "detalle": detalle})

    cuenta = a.leer_cuenta(enc["plataforma"], enc["nicho"]) or {}
    try:
        rec = _publicador(enc["plataforma"]).recuperar({"publish_id": enc.get("publish_id")}, cuenta, registrar)
    except Exception as e:   # noqa: BLE001
        rec = None
        registrar("error", f"no se pudo recuperar: {type(e).__name__}", {"excepcion": str(e)[:300]})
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
