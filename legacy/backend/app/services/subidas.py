"""
subidas.py — CLIP-180 (5C): videos que el operador sube desde Fuentes, porque YouTube no deja descargarlos desde la nube.

El archivo llega por partes y se puede retomar: lo recibido queda en `stream_data/_subidas/<cliente>__<id>/`. Al terminar pasa a
su sesión como `stream_completo.mp4`, donde el pipeline espera la descarga: la da por hecha y sigue igual que siempre.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.directos import limpieza, nube_maquina
from app.paths import STREAM_DATA
from core import exclusion
from investigacion import fuentes_estaticas as fe, tipos_fuente as tf

CARPETA = "_subidas"
PARTE_MAX = 16 * 1024 * 1024
RESERVA = 1_000_000_000          # libre después de subir, para los clips
ABANDONADA_S = 3 * 86400
_candado = threading.Lock()


class SubidaError(ValueError):
    """Explicable al operador."""


class NoCoincide(SubidaError):
    """El archivo dura distinto que el video de la lista: puede ser otro."""


def hay_que_subir(video: dict) -> bool:
    """¿Falta el archivo? Sin enlace, siempre; los de YouTube, solo en la nube (2026-12-31: 19 de 20 intentos bloqueados)."""
    if fe.archivo_listo(video):
        return False
    return not video.get("url") or (nube_maquina.activa() and tf.plataforma_de(video["url"]) == "YouTube")


def _seguro(texto: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in texto)[:60]


def _carpeta(nicho: str, vid: str) -> Path:
    return STREAM_DATA / CARPETA / f"{_seguro(nicho)}__{_seguro(vid)}"


def _pendiente(nicho: str, vid: str) -> dict:
    video = fe.estado_actual(fe.leer_historial(nicho)).get(vid)
    if not video or video.get("estado") not in ("nuevo", "error"):
        raise SubidaError("Ese video ya se procesó, se descartó o no está en la lista.")
    return video


def _recibido(carpeta: Path) -> int:
    video = carpeta / "video.mp4"
    return video.stat().st_size if video.exists() else 0


def _id_de(link: str) -> str:
    m = (re.search(r"(?:v=|youtu\.be/|/shorts/|/live/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", link)
         if tf.plataforma_de(link) == "YouTube" else re.search(r"kick\.com/[^/]+/videos/([0-9a-f-]{36})", link))
    return m.group(1) if m else "enlace-" + hashlib.sha1(link.encode()).hexdigest()[:12]


def registrar(nicho: str, titulo: str, rol: str, nombre: str, total: int, link: str = "", canal: str = "", fecha: str = "") -> str:
    """Un video que no salió de la búsqueda entra a la lista. Devuelve su id (el mismo si ya estaba por procesar)."""
    titulo, link, canal = titulo.strip(), link.strip(), canal.strip()
    if rol not in ("propio", "medios"):
        raise SubidaError("Elige si el video es del cliente o de TV / prensa.")
    if not titulo:
        raise SubidaError("Escribe un título.")
    if link and not re.match(r"https?://", link):
        raise SubidaError("El enlace tiene que empezar con http:// o https://.")
    if rol == "medios" and not canal:
        raise SubidaError("Escribe de qué canal o medio es el video.")
    if not canal:                      # el nombre del canal ayuda a reconocer quién habla
        canal = next((c.get("nombre") for c in fe.cargar_config(nicho).get("canales") or [] if c.get("rol") == "propio"), "") or ""
    motivo = exclusion.motivo(canal=canal)
    if motivo:
        raise SubidaError(f"No se puede usar: {motivo}")
    try:
        publicado = datetime.strptime(fecha, "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc).isoformat() if fecha else None
    except ValueError:
        raise SubidaError("La fecha no es válida.") from None
    vid = _id_de(link) if link else "archivo-" + hashlib.sha1(f"{nombre}|{total}".encode()).hexdigest()[:12]
    historial = fe.leer_historial(nicho)
    estado = (fe.estado_actual(historial).get(vid) or {}).get("estado")
    if estado in ("nuevo", "error"):
        return vid
    if estado in fe.ESTADOS_CERRADOS or vid in fe.ids_ya_procesados(fe._stream_data()):
        raise SubidaError("Ese video ya se procesó.")
    fe._guardar_historial(nicho, historial + [{
        "id": vid, "url": link, "titulo": titulo, "canal": canal, "rol": rol, "fuente": "subido", "publicado": publicado,
        "detectado": datetime.now(timezone.utc).isoformat(timespec="seconds"), "estado": "nuevo", "por": "", "motivo": fe.MOTIVO_MANUAL}])
    return vid


def _limpiar_abandonadas(salvo: Path) -> None:
    for c in (STREAM_DATA / CARPETA).glob("*__*"):
        if c != salvo and c.is_dir() and time.time() - max(f.stat().st_mtime for f in (c, *c.iterdir())) > ABANDONADA_S:
            shutil.rmtree(c, ignore_errors=True)


def empezar(nicho: str, vid: str, nombre: str, total: int) -> int:
    """Prepara la subida. Devuelve cuántos bytes ya están: el mismo archivo sigue donde quedó."""
    _pendiente(nicho, vid)
    if total <= 0:
        raise SubidaError("El archivo está vacío.")
    carpeta, datos = _carpeta(nicho, vid), {"nombre": nombre, "bytes": total}
    with _candado:
        carpeta.mkdir(parents=True, exist_ok=True)
        _limpiar_abandonadas(carpeta)
        info = carpeta / "subida.json"
        if not info.exists() or json.loads(info.read_text(encoding="utf-8")) != datos:
            (carpeta / "video.mp4").unlink(missing_ok=True)
            info.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        listo = _recibido(carpeta)
        if not limpieza.hacer_sitio(total - listo + RESERVA):
            raise SubidaError("No hay espacio en el disco para ese video. Termina de revisar otros o súbelo más liviano.")
        return listo


def _total(carpeta: Path) -> int:
    try:
        return json.loads((carpeta / "subida.json").read_text(encoding="utf-8"))["bytes"]
    except (OSError, ValueError, KeyError):
        raise SubidaError("Esa subida ya no existe: vuelve a elegir el archivo.") from None


def recibir(nicho: str, vid: str, desde: int, parte: bytes) -> int:
    """Agrega una parte si es la que sigue. Devuelve cuánto hay; si no era la que tocaba, la pantalla sigue desde ahí."""
    carpeta = _carpeta(nicho, vid)
    with _candado:
        total, listo = _total(carpeta), _recibido(carpeta)
        if desde != listo or not parte:
            return listo
        if listo + len(parte) > total:
            raise SubidaError("Llegó más de lo que pesa el archivo: vuelve a elegirlo.")
        try:
            with open(carpeta / "video.mp4", "ab") as f:
                f.write(parte)
        except OSError:                # disco lleno: que no quede media parte
            with open(carpeta / "video.mp4", "ab") as f:
                f.truncate(listo)
            raise SubidaError("El disco se llenó. Lo ya subido se conserva.") from None
        return listo + len(parte)


def cancelar(nicho: str, vid: str) -> None:
    with _candado:
        shutil.rmtree(_carpeta(nicho, vid), ignore_errors=True)


def _duracion(video: Path) -> float:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(video)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45)
        dato = json.loads(r.stdout or "{}")
        tipos, dura = {s.get("codec_type") for s in dato.get("streams") or []}, float(dato["format"]["duration"])
    except (ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        raise SubidaError("El archivo no es un video que se pueda leer.") from None
    if "video" not in tipos or dura <= 0:
        raise SubidaError("El archivo no tiene imagen.")
    if "audio" not in tipos:
        raise SubidaError("El video no tiene audio: sin voz no se pueden sacar clips.")
    return dura


def terminar(nicho: str, vid: str, aunque_difiera: bool = False) -> str:
    """Comprueba el video completo y lo deja en su sesión. Devuelve la sesión."""
    video, carpeta = _pendiente(nicho, vid), _carpeta(nicho, vid)
    if fe.archivo_listo(video):        # ya se había terminado: repetir no hace daño
        return video["sesion"]
    with _candado:
        if _recibido(carpeta) != _total(carpeta):
            raise SubidaError("El archivo no llegó completo: vuelve a elegirlo y sigue donde quedó.")
        dura, esperada = _duracion(carpeta / "video.mp4"), video.get("duracion_s")
        if esperada and not aunque_difiera and abs(dura - esperada) > max(30, esperada * 0.05):
            raise NoCoincide(f"El archivo dura {tf.duracion_texto(dura)} y el video de la lista, {tf.duracion_texto(esperada)}. ¿Es el correcto?")
        sesion = fe.sesion_de(video)
        destino = STREAM_DATA / sesion
        if (destino / "stream_completo.mp4").exists():
            raise SubidaError("Ese video ya tiene una sesión: revísala en Sesiones.")
        destino.mkdir(parents=True, exist_ok=True)
        url = video.get("url") or ""
        meta = {"id": vid, "title": video.get("titulo") or "", "uploader": video.get("canal") or "", "duration": round(dura), "webpage_url": url,
                "upload_date": (video.get("publicado") or "")[:10].replace("-", "") or None, "clipeo_subido": True,
                "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if tf.plataforma_de(url) == "YouTube" else None}
        (destino / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        (carpeta / "video.mp4").replace(destino / "stream_completo.mp4")
        shutil.rmtree(carpeta, ignore_errors=True)
        fe._guardar_historial(nicho, fe.leer_historial(nicho) + [{"id": vid, "sesion": sesion, "duracion_s": round(dura)}])
    return sesion


def olvidar(nicho: str, vid: str) -> None:
    """Al descartar un video se borra lo subido, si nunca se llegó a procesar."""
    cancelar(nicho, vid)
    sesion = (fe.estado_actual(fe.leer_historial(nicho)).get(vid) or {}).get("sesion")
    carpeta = STREAM_DATA / sesion if sesion else None
    if carpeta and carpeta.is_dir() and {f.name for f in carpeta.iterdir()} <= {"metadata.json", "stream_completo.mp4"}:
        shutil.rmtree(carpeta, ignore_errors=True)
