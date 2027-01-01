"""
kick_noche.py — CLIP-181: de madrugada, la máquina de AWS procesa sola los directos grabados de Kick.

- **Qué:** los canales de Kick propios y activos (Administrar fuentes) de los clientes que ya están en la nube. Van antes que lo
  grabado de TikTok, porque Kick los borra a los 7 días, y gastan el mismo cupo de la noche (turno.py).
- **Nunca:** lo ya procesado, lo que descartó el operador, ni lo que ya se grabó desde TikTok a la misma hora.
- **Registro:** el mismo historial de Fuentes, con `por: noche`. La cola de la noche vive en `_turno.json` (clave `kick`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.directos import limpieza, nube, nube_maquina, vigilante
from app.paths import STREAM_DATA
from captura import directos
from investigacion import comun, fuentes_estaticas as fe, tipos_fuente as tf

MINIMO_S = 180
INTENTOS = 3
BYTES_POR_S = 800_000            # 1080p de Kick: hasta 700 KB/s medidos
RESERVA = 1_000_000_000          # libre después de descargar, para los clips
POR = "noche"


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _anotar(nicho: str, **fila) -> None:
    fe._guardar_historial(nicho, fe.leer_historial(nicho) + [fila])


def _canales(nicho: str) -> list[dict]:
    config = fe.cargar_config(nicho)
    return [c for c in config.get("canales") or [] if config.get("activo", True) and c.get("plataforma") == "kick"
            and c.get("rol") == "propio" and fe.se_revisa(c)]


def _hora(valor) -> datetime | None:
    try:
        return datetime.fromisoformat(valor).astimezone() if valor else None      # sin zona: hora local de la máquina
    except ValueError:
        return None


def _ya_grabado(video: dict, nicho: str, capturas: list[dict]) -> bool:
    """¿La mitad o más de este directo ya se grabó desde otra plataforma? El cliente puede transmitir en las dos a la vez."""
    if not video["publicado"]:
        return False
    desde, hasta, comun_s = video["publicado"], video["publicado"] + timedelta(seconds=video["duracion_s"]), 0.0
    for c in capturas:
        ini, fin = _hora(c.get("inicio")), _hora(c.get("fin") or next((t.get("fin") for t in reversed(c.get("trozos") or [])), None))
        if not fin and c.get("estado") == "grabando":
            fin = datetime.now(timezone.utc)
        if c.get("nicho") == nicho and ini and fin:      # sin hora de fin no se sabe: mejor repetir que perder
            comun_s += max(0.0, (min(hasta, fin) - max(desde, ini)).total_seconds())
    return comun_s >= video["duracion_s"] / 2


def _nuevos(nicho: str, capturas: list[dict]) -> list[dict]:
    """Los directos de Kick que faltan procesar, del más antiguo al más nuevo. Quedan en la lista de Fuentes."""
    actual, hechos, salida = fe.estado_actual(fe.leer_historial(nicho)), fe.ids_ya_procesados(fe._stream_data()), []
    for canal in _canales(nicho):
        for v in fe.leer_canal(canal):
            previo = actual.get(v["id"]) or {}
            if fe._cerrado(previo) or v["id"] in hechos or v["duracion_s"] < MINIMO_S:
                continue
            estado, motivo = fe.decidir(v, canal, [])
            if estado == "nuevo" and _ya_grabado(v, nicho, capturas):
                estado, motivo = "descartado", "ya se grabó desde TikTok a la misma hora"
            if (previo.get("estado"), previo.get("motivo")) != (estado, motivo) and not (estado == previo.get("estado") == "nuevo"):
                _anotar(nicho, id=v["id"], url=v["url"], titulo=v["titulo"], canal=canal.get("nombre"), rol="propio", detectado=_ahora(),
                        publicado=v["publicado"].isoformat() if v["publicado"] else None, estado=estado, motivo=motivo, duracion_s=v["duracion_s"])
            if estado == "nuevo":
                salida.append(v)
    return sorted(salida, key=lambda v: v["publicado"] or datetime.now(timezone.utc))


def buscar(dato: dict, capturas: list[dict], tope: float, corto: float) -> bool:
    """Una vez por noche y cliente, arma la cola dentro del cupo. True si cambió algo de `dato`."""
    kick, cambio = dato.setdefault("kick", {"cola": [], "vistos": [], "fallos": {}, "avisos": []}), False
    for nicho in nube_maquina.nichos():
        if nicho in kick["vistos"] or not _canales(nicho):
            continue
        cambio = True
        try:
            nuevos = _nuevos(nicho, [*capturas, *nube._estado["capturas"]])
        except (tf.FuenteError, OSError) as e:
            kick["fallos"][nicho] = kick["fallos"].get(nicho, 0) + 1
            if kick["fallos"][nicho] >= INTENTOS:
                kick["vistos"].append(nicho)
                kick["avisos"].append(f"- Kick de {nicho}: no se pudo mirar si hay directos nuevos ({e})")
            continue
        kick["vistos"].append(nicho)
        cupo = dato["directos"].setdefault(nicho, [])
        for v in nuevos:
            if v["duracion_s"] >= corto:
                if len(cupo) >= tope:
                    continue
                cupo.append(f"kick:{v['id']}")
            kick["cola"].append({"nicho": nicho, "id": v["id"]})
    return cambio


def lanzar(dato: dict, guardar) -> str | None:
    """Manda al pipeline el siguiente de la cola, si no hay nada en proceso."""
    from app.services import pipeline_runner
    kick = dato.get("kick") or {}
    if not kick.get("cola") or not vigilante._candado.acquire(timeout=5):      # nunca a la vez que un directo de TikTok
        return None
    try:
        while kick["cola"] and not pipeline_runner.sesiones_activas():
            item = kick["cola"].pop(0)
            guardar(dato)          # antes de lanzar: pase lo que pase, no se repite sin fin
            nicho, video = item["nicho"], fe.estado_actual(fe.leer_historial(item["nicho"])).get(item["id"]) or {}
            if video.get("estado") != "nuevo":      # lo descartó o lo procesó el operador mientras tanto
                continue
            if not limpieza.hacer_sitio(video["duracion_s"] * BYTES_POR_S + RESERVA):
                kick["avisos"].append(f"- Kick de {nicho}, «{video['titulo']}»: no hay espacio en el disco")
                guardar(dato)
                continue
            sesion = fe.sesion_de(video)
            _anotar(nicho, id=item["id"], estado="procesando", por=POR, sesion=sesion, inicio=datetime.now().isoformat(timespec="seconds"))
            pipeline_runner.launch_trozo(video["url"], sesion, nicho)
            return sesion
    finally:
        vigilante._candado.release()
    return None


def _lanzados() -> list[tuple[str, dict]]:
    return [(n, f) for n in nube_maquina.nichos() if (comun.carpeta_nicho(n) / "fuentes_historial.jsonl").exists()
            for f in fe.estado_actual(fe.leer_historial(n)).values()
            if f.get("por") == POR and f.get("estado") in ("procesando", "error") and f.get("sesion")]


def _completa(sesion: str) -> bool:
    chunks = ((directos.leer_json(STREAM_DATA / sesion / "pipeline_estado.json") or {}).get("chunks") or {}).values()
    return bool(chunks) and all(c.get("estado") == "completado" for c in chunks)


def cerrar() -> None:
    """Anota en Fuentes cómo terminó cada uno, también si la máquina se apagó a la mitad."""
    from app.services import pipeline_runner
    activas = pipeline_runner.sesiones_activas()
    for nicho, f in _lanzados():
        estado = "procesado" if _completa(f["sesion"]) else "error"
        if f["sesion"] not in activas and estado != f["estado"]:
            _anotar(nicho, id=f["id"], estado=estado, procesado=datetime.now().isoformat(timespec="seconds"))


def a_medias(desde: datetime) -> list[tuple[str, str, str]]:
    """(sesión, enlace, cliente) de lo lanzado después de `desde` que no está corriendo y no terminó."""
    from app.services import pipeline_runner
    activas = pipeline_runner.sesiones_activas()
    return [(f["sesion"], f["url"], n) for n, f in _lanzados()
            if f["sesion"] not in activas and (STREAM_DATA / f["sesion"]).is_dir() and datetime.fromisoformat(f["inicio"]) >= desde
            and not _completa(f["sesion"])]
