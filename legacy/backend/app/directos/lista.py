"""
lista.py — CLIP-162: lo que la sección Directos muestra de cada directo grabado.

Junta la captura con la sesión del pipeline de cada trozo y resume todo en una `situacion`, para que la lista se
entienda sin abrir nada. También ubica los videos de los trozos y prepara la miniatura.
"""

from __future__ import annotations

import subprocess
import threading
from datetime import datetime
from pathlib import Path

from app.directos import nube, vigilante
from app.paths import STREAM_DATA
from app.services import state_reader
from captura import directos

ARCHIVO_MINIATURA = "miniatura.jpg"
_miniaturas = threading.Semaphore(2)      # la primera vez se piden todas juntas: ffmpeg de a pocas
_TERMINADAS = ("finalizado", "esperando_revision")


def _clips(sesion: Path) -> int:
    return sum(1 for _ in (sesion / "clips").glob("*.mp4"))


def _trozo(trozo: dict, carpeta: Path, marca: dict, pedido: bool, automatico: bool, activas: dict) -> dict:
    sesion = marca.get("sesion")
    estado, clips = None, None
    if sesion:
        ruta = STREAM_DATA / sesion
        estado = state_reader._session_summary(ruta, activas)["estado"] if ruta.is_dir() else "borrada"
        clips = _clips(ruta)
    hay_video = bool(trozo.get("archivo")) and (carpeta / trozo["archivo"]).is_file()
    libre = not sesion and not marca.get("omitido") and trozo.get("estado") in ("listo", "parcial")
    return {**trozo, "sesion": sesion, "omitido": marca.get("omitido"), "sesion_estado": estado, "clips": clips,
            "hay_video": hay_video, "procesable": libre and hay_video and not automatico and not pedido,
            "en_espera": libre and hay_video and (automatico or pedido)}


def situacion(estado: str, trozos: list[dict]) -> str:
    """grabando · procesando · en_espera · fallo · por_procesar · listo · vacia (no quedó nada que procesar)."""
    if estado == "grabando":
        return "grabando"
    if any(t["sesion_estado"] == "corriendo" for t in trozos):
        return "procesando"
    if any(t["en_espera"] for t in trozos):
        return "en_espera"
    if any(t["sesion"] and t["sesion_estado"] not in (*_TERMINADAS, "borrada") for t in trozos):
        return "fallo"
    if any(t["procesable"] for t in trozos):
        return "por_procesar"
    return "listo" if any(t["sesion"] for t in trozos) else "vacia"


def completar(cap: dict, activas: dict) -> dict:
    carpeta = STREAM_DATA / cap["carpeta"]
    marcas = vigilante.procesados(cap["carpeta"])
    pedidos = nube.trozos_pedidos(cap["carpeta"])
    automatico = vigilante.pasa_solo(cap)
    trozos = [_trozo(t, carpeta, marcas.get(t["id"]) or {}, pedidos is None or t["id"] in pedidos, automatico, activas)
              for t in cap.get("trozos") or []]
    return {**cap, "trozos": trozos, "situacion": situacion(cap.get("estado") or "", trozos),
            "proceso_pedido": pedidos is None or bool(pedidos)}


# ── Video y miniatura ────────────────────────────────────────

def _captura(carpeta: str) -> tuple[Path, dict]:
    if Path(carpeta).name != carpeta or not carpeta.startswith(directos.PREFIJO):
        raise FileNotFoundError(carpeta)
    ruta = STREAM_DATA / carpeta
    cap = directos.leer_json(ruta / directos.ARCHIVO_ESTADO)
    if not cap:
        raise FileNotFoundError(carpeta)
    return ruta, cap


def video(carpeta: str, trozo_id: str) -> Path:
    """El archivo sale del estado de la captura, nunca de lo que llega en la URL."""
    ruta, cap = _captura(carpeta)
    archivo = next((t.get("archivo") for t in cap.get("trozos") or [] if t.get("id") == trozo_id), None)
    if not archivo or not (ruta / Path(archivo).name).is_file():
        raise FileNotFoundError(trozo_id)
    return ruta / Path(archivo).name


def _segundos(trozo: dict) -> float:
    try:
        return (datetime.fromisoformat(trozo["fin"]) - datetime.fromisoformat(trozo["inicio"])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return 0.0


def miniatura(carpeta: str) -> Path:
    """Un cuadro del trozo más largo, a un tercio (el comienzo suele ser una pantalla de espera). Se hace una vez."""
    ruta, cap = _captura(carpeta)
    destino = ruta / ARCHIVO_MINIATURA
    if destino.is_file():
        return destino
    con_video = [t for t in cap.get("trozos") or [] if (ruta / Path(t.get("archivo") or "?").name).is_file()]
    if not con_video:
        raise FileNotFoundError(carpeta)
    trozo = max(con_video, key=_segundos)
    parcial = ruta / f"{ARCHIVO_MINIATURA}.{threading.get_ident()}.jpg"
    with _miniaturas:
        for inicio in (_segundos(trozo) / 3, 0):
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{inicio:.1f}", "-i",
                            str(ruta / Path(trozo["archivo"]).name), "-frames:v", "1", "-vf", "scale=162:-2",
                            "-q:v", "4", str(parcial)], capture_output=True, timeout=60)
            if parcial.is_file() and parcial.stat().st_size:
                parcial.replace(destino)
                return destino
    parcial.unlink(missing_ok=True)
    raise FileNotFoundError(carpeta)
