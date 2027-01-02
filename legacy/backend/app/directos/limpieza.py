"""
limpieza.py — CLIP-179: borra de la máquina de AWS el video original de los directos ya revisados.

- **Qué:** solo `trozo_NNN.mp4` de lo grabado por la nube y `stream_completo.mp4` de lo subido por el operador (CLIP-180)
  o descargado de Kick (CLIP-181). Clips, transcripciones, decisiones y miniatura se quedan.
- **Cuándo:** LIMPIEZA_DIAS (2) después de terminar la revisión de ese trozo; antes si hace falta sitio para traer un directo.
- **Nunca:** lo que no se procesó, falló, espera revisión o está en proceso. Tampoco nada de la PC (nube_maquina.activa()).
- Nace apagada: LIMPIEZA_VIDEOS=1 la enciende. Cada borrado queda en `_limpieza.jsonl`.

    python -m app.directos.limpieza      # desde legacy/backend: lista lo que hay para borrar, sin borrar nada
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

from app.directos import nube_maquina, vigilante
from app.paths import STREAM_DATA
from captura import directos

ARCHIVO = "_limpieza.jsonl"
_candado = threading.Lock()


def encendida() -> bool:
    return nube_maquina.activa() and os.environ.get("LIMPIEZA_VIDEOS") == "1"


def _dias() -> float:
    return float(os.environ.get("LIMPIEZA_DIAS") or 2)


def _revisado(sesion: str, marca: dict) -> datetime | None:
    """Cuándo dejó de hacer falta el video. None si todavía hace falta, o ante la duda."""
    ruta = STREAM_DATA / sesion
    if not ruta.is_dir():      # el operador borró la sesión
        cuando = marca.get("ts")
    else:
        fin = ((directos.leer_json(ruta / "pipeline_estado.json") or {}).get("pasos") or {}).get("fin") or {}
        cuando = fin.get("fin") if fin.get("estado") == "ok" else None
    try:
        return datetime.fromisoformat(cuando) if cuando else None
    except (TypeError, ValueError):
        return None


def revisados() -> list[dict]:
    """Videos originales que ya no hacen falta, del revisado hace más tiempo al más reciente."""
    from app.services import pipeline_runner, recortes
    activas, salida = {*pipeline_runner.sesiones_activas(), *recortes.sesiones()}, []      # un re-corte usa el original
    for cap in directos.capturas(STREAM_DATA):
        if cap.get("origen") != "nube":
            continue
        marcas = vigilante.procesados(cap["carpeta"])
        for trozo in cap.get("trozos") or []:
            marca = marcas.get(trozo["id"]) or {}
            sesion = marca.get("sesion")
            if not sesion or sesion in activas or not trozo.get("archivo"):
                continue
            video = STREAM_DATA / cap["carpeta"] / Path(trozo["archivo"]).name
            cuando = _revisado(sesion, marca)
            if cuando and video.is_file():
                salida.append({"video": video, "sesion": sesion, "revisado": cuando, "bytes": video.stat().st_size})
    for ficha in STREAM_DATA.glob("*/metadata.json"):
        sesion, video = ficha.parent.name, ficha.parent / "stream_completo.mp4"
        if sesion in activas or not video.is_file():
            continue
        dato = directos.leer_json(ficha) or {}
        if not dato.get("clipeo_subido") and dato.get("extractor") != "kick_vod_clipeo":
            continue
        cuando = _revisado(sesion, {})
        if cuando:
            salida.append({"video": video, "sesion": sesion, "revisado": cuando, "bytes": video.stat().st_size})
    return sorted(salida, key=lambda v: v["revisado"])


def _borrar(v: dict, motivo: str) -> None:
    from app.directos import lista
    try:
        if v["video"].name != "stream_completo.mp4":
            lista.miniatura(v["video"].parent.name)  # la pantalla la necesita y sale del video
    except Exception as e:  # noqa: BLE001 — sin miniatura se ve igual
        print(f"[LIMPIEZA] sin miniatura: {type(e).__name__}", flush=True)
    v["video"].unlink()
    with open(STREAM_DATA / ARCHIVO, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "video": f"{v['video'].parent.name}/{v['video'].name}",
                            "bytes": v["bytes"], "revisado": v["revisado"].isoformat(), "motivo": motivo}, ensure_ascii=False) + "\n")
    print(f"[LIMPIEZA] {v['video'].parent.name}/{v['video'].name}: {v['bytes'] / 1e6:.0f} MB ({motivo})", flush=True)


def limpiar(ahora: datetime | None = None) -> int:
    """Borra lo que cumplió su plazo. Devuelve cuántos videos borró."""
    if not encendida():
        return 0
    limite = (ahora or datetime.now()) - timedelta(days=_dias())
    with _candado:
        vencidos = [v for v in revisados() if v["revisado"] <= limite]
        for v in vencidos:
            _borrar(v, "plazo cumplido")
    return len(vencidos)


def hacer_sitio(necesita: int) -> bool:
    """¿Hay `necesita` bytes libres? Si no, adelanta el borrado de lo ya revisado, y solo si con eso alcanza."""
    def libre() -> int:
        return shutil.disk_usage(STREAM_DATA).free
    if libre() >= necesita:
        return True
    if not encendida():
        return False
    with _candado:
        videos = revisados()
        if libre() + sum(v["bytes"] for v in videos) < necesita:
            return False
        for v in videos:
            if libre() >= necesita:
                break
            _borrar(v, "falta sitio")
    return libre() >= necesita


if __name__ == "__main__":
    ahora = datetime.now()
    for v in revisados():
        toca = v["revisado"] + timedelta(days=_dias())
        print(f"{v['video'].parent.name}/{v['video'].name}  {v['bytes'] / 1e6:.0f} MB  revisado {v['revisado']:%d/%m %H:%M}  "
              + ("se borraría ya" if toca <= ahora else f"se borraría el {toca:%d/%m %H:%M}"))
    print(f"Borrado automático: {'encendido' if encendida() else 'apagado'}. "
          f"Libres: {shutil.disk_usage(STREAM_DATA).free / 1e9:.1f} GB")
