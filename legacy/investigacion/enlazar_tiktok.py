"""
enlazar_tiktok.py — CLIP-69: enlaza solo cada video publicado en TikTok con el clip de Clipeo que lo originó.

    python -m investigacion.enlazar_tiktok zapatillas_peru [--simular]

El operador publica desde la app los borradores que Clipeo envía (estado `en_bandeja`); hasta ahora el link había que
pegarlo a mano en la revisión. Este módulo lee el PERFIL PÚBLICO de la cuenta (`publicacion.tiktok_perfil` del nicho)
con yt-dlp — solo lectura: nunca publica, edita ni borra — y empareja cada video con un borrador enviado:
  - misma duración (±1 s), y
  - publicado después de que Clipeo envió el borrador.
Si hay más de un borrador posible, compara la portada pública del video con los cuadros clave de cada clip (CLIP-151);
si la imagen no es concluyente no adivina: lo informa para pegarlo a mano. Registra en `publicados.jsonl` (el mismo
archivo del link pegado a mano), sin duplicar ni pisar. `medir_publicados` lo llama antes de medir.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from operator import mul
from pathlib import Path

import yaml

from investigacion import comun

LEGACY = Path(__file__).resolve().parent.parent
TOLERANCIA_S = 1.0
# CLIP-151: parecido entre la portada y un cuadro del clip (1 = idéntico). Medido con 69 videos de Tío Yolu: el clip
# correcto dio 0,997 o más y el mejor de los otros, 0,87.
ANCHO_IMG, ALTO_IMG = 36, 64
PARECIDO_MIN, VENTAJA_MIN = 0.95, 0.05


def perfil(nicho: str) -> str | None:
    ruta = LEGACY / "contexto" / "nichos" / f"{nicho}.yaml"
    try:
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    except OSError:
        return None
    return ((datos.get("publicacion") or {}).get("tiktok_perfil") or "").strip() or None


def listar_perfil(handle: str, n: int | None = None) -> list[dict]:
    """Videos del perfil público (todos, o los últimos n) → [{id, url, duracion, publicado (UTC), portada (url)}]."""
    import yt_dlp
    usuario = handle.lstrip("@")
    opciones = {"quiet": True, "no_warnings": True, "extract_flat": True, **({"playlistend": n} if n else {})}
    with yt_dlp.YoutubeDL(opciones) as ydl:
        info = ydl.extract_info(f"https://www.tiktok.com/@{usuario}", download=False) or {}
    videos = []
    for e in info.get("entries") or []:
        if not e.get("id") or e.get("timestamp") is None:
            continue
        videos.append({"id": str(e["id"]), "url": f"https://www.tiktok.com/@{usuario}/video/{e['id']}",
                       "duracion": float(e.get("duration") or 0),
                       "publicado": datetime.fromtimestamp(e["timestamp"], tz=timezone.utc),
                       "portada": next((m.get("url") for m in e.get("thumbnails") or [] if m.get("url")), None)})
    return videos


def duracion_video(ruta: str | Path) -> float | None:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


# ── Reconocer el clip por su imagen (CLIP-151) ──────────────

def _normalizar(pixeles: bytes) -> list[float]:
    media = sum(pixeles) / len(pixeles)
    v = [x - media for x in pixeles]
    largo = sum(map(mul, v, v)) ** 0.5 or 1.0
    return [x / largo for x in v]


def imagen_portada(url: str) -> list[float] | None:
    """La portada pública del video, reducida a grises (se lee en memoria, no se guarda)."""
    from PIL import Image
    try:
        pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(pedido, timeout=20) as resp:
            img = Image.open(BytesIO(resp.read())).convert("L").resize((ANCHO_IMG, ALTO_IMG), Image.BOX)
    except Exception:  # noqa: BLE001 — sin portada el video queda ambiguo, como antes
        return None
    return _normalizar(img.tobytes())


def imagenes_clip(ruta: str | Path) -> list[list[float]]:
    """Los cuadros clave del clip, empezando por el primero (decodificarlo entero tarda mucho más)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-skip_frame", "nokey", "-i", str(ruta), "-an", "-vf",
                        f"scale={ANCHO_IMG}:{ALTO_IMG}:flags=area,format=gray", "-fps_mode", "passthrough",
                        "-f", "rawvideo", "-"], capture_output=True)
    tam = ANCHO_IMG * ALTO_IMG
    return [_normalizar(r.stdout[i:i + tam]) for i in range(0, len(r.stdout) - tam + 1, tam)]


def comparador(portada=imagen_portada, cuadros=imagenes_clip) -> Callable[[dict, list[dict]], dict | None]:
    """Función (video, candidatos) → el candidato cuya imagen coincide, o None si no es concluyente."""
    vistos: dict[str, list] = {}

    def elegir(video: dict, candidatos: list[dict]) -> dict | None:
        img = portada(video["portada"]) if video.get("portada") else None
        if img is None:
            return None
        nuevas = [b["ruta"] for b in candidatos if b.get("ruta") and b["ruta"] not in vistos]
        with ThreadPoolExecutor(4) as ex:
            vistos.update(zip(nuevas, ex.map(cuadros, nuevas)))
        notas = sorted(((max((sum(map(mul, img, c)) for c in vistos.get(b.get("ruta"), [])), default=0.0), i)
                        for i, b in enumerate(candidatos)), reverse=True)
        segundo = notas[1][0] if len(notas) > 1 else 0.0
        return candidatos[notas[0][1]] if notas[0][0] >= PARECIDO_MIN and notas[0][0] - segundo >= VENTAJA_MIN else None
    return elegir


def _base() -> Path:
    from investigacion.medir_publicados import _base_publicacion
    return _base_publicacion()


def borradores(nicho: str, base: Path | None = None, duracion=duracion_video) -> list[dict]:
    """Borradores de TikTok que Clipeo envió (en_bandeja) → [{session_id, clip_id, enviada, duracion, ruta}]."""
    base = base or _base()
    if not base.exists():
        return []
    conn = sqlite3.connect(str(base))
    try:
        filas = conn.execute("SELECT session_id, clip_id, enviada_en, ruta_video FROM publicaciones "
                             "WHERE plataforma='tiktok' AND nicho=? AND estado='en_bandeja' AND enviada_en IS NOT NULL",
                             (nicho,)).fetchall()
    finally:
        conn.close()
    salida = []
    for sid, clip, enviada, ruta in filas:
        dur = duracion(ruta) if ruta else None
        if dur is None:
            continue
        salida.append({"session_id": sid, "clip_id": clip, "duracion": dur, "ruta": ruta,
                       "enviada": datetime.fromisoformat(enviada).astimezone(timezone.utc)})
    return salida


def ya_enlazados(nicho: str) -> tuple[set[str], set[tuple]]:
    """(ids de video ya registrados, (sesión, clip) ya enlazados en TikTok)."""
    archivo = comun.carpeta_nicho(nicho) / "publicados.jsonl"
    ids, clips = set(), set()
    if archivo.exists():
        for l in archivo.read_text(encoding="utf-8").splitlines():
            if l.strip():
                r = json.loads(l)
                if r.get("plataforma", "tiktok") == "tiktok":
                    ids.add(str(r.get("video_id") or r.get("url", "").rstrip("/").rsplit("/", 1)[-1]))
                    clips.add((r.get("session_id"), r.get("clip_id")))
    return ids, clips


def emparejar(videos: list[dict], pendientes: list[dict],
              elegir: Callable[[dict, list[dict]], dict | None] | None = None) -> tuple[list[tuple[dict, dict]], list[dict]]:
    """(enlaces [(video, borrador)], ambiguos [{video, candidatos}]). Por duración y orden en el tiempo; con `elegir`,
    los que tienen varios candidatos se deciden primero por imagen, y lo que queda libre se decide por descarte."""
    enlaces, ambiguos, usados = [], [], set()
    orden = sorted(videos, key=lambda x: x["publicado"])

    def candidatos(v: dict) -> list[dict]:
        return [b for b in pendientes if (b["session_id"], b["clip_id"]) not in usados
                and abs(b["duracion"] - v["duracion"]) <= TOLERANCIA_S and b["enviada"] <= v["publicado"]]

    def unir(v: dict, b: dict) -> None:
        usados.add((b["session_id"], b["clip_id"]))
        enlaces.append((v, b))

    for v in orden if elegir else []:
        cands = candidatos(v)
        b = elegir(v, cands) if len(cands) > 1 else None
        if b:
            unir(v, b)
    hechos = {v["id"] for v, _ in enlaces}
    for v in orden:
        if v["id"] in hechos:
            continue
        cands = candidatos(v)
        if len(cands) == 1:
            unir(v, cands[0])
        elif len(cands) > 1:
            ambiguos.append({"video": v, "candidatos": [f"{b['session_id']}/{b['clip_id']}" for b in cands]})
    return enlaces, ambiguos


def enlazar(nicho: str, simular: bool = False, lector=listar_perfil, base: Path | None = None,
            duracion=duracion_video, elegir=None) -> dict:
    handle = perfil(nicho)
    if not handle:
        return {"error": "falta publicacion.tiktok_perfil en el YAML del nicho", "enlazados": [], "ambiguos": []}
    try:
        videos = lector(handle)
    except Exception as e:  # noqa: BLE001 — TikTok puede cambiar o pedir verificación: seguir con los links a mano
        return {"error": f"no se pudo leer el perfil de TikTok ({str(e)[:120]})", "enlazados": [], "ambiguos": []}
    ids, clips = ya_enlazados(nicho)
    videos = [v for v in videos if v["id"] not in ids]
    pendientes = [b for b in borradores(nicho, base, duracion) if (b["session_id"], b["clip_id"]) not in clips]
    enlaces, ambiguos = emparejar(videos, pendientes, elegir or comparador())
    hechos = []
    for v, b in enlaces:
        registro = {"fecha": datetime.now().isoformat(timespec="seconds"), "session_id": b["session_id"],
                    "clip_id": b["clip_id"], "plataforma": "tiktok", "video_id": v["id"], "url": v["url"],
                    "origen": "automatico"}
        if not simular:
            comun.registrar_publicado(nicho, registro)
        hechos.append(registro)
    return {"error": None, "enlazados": hechos, "ambiguos": ambiguos}


def main() -> None:
    for flujo in (sys.stdout, sys.stderr):   # consola de Windows (cp1252): que una flecha o un emoji no lo tumbe
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="CLIP-69: enlaza los videos publicados en TikTok con sus clips")
    ap.add_argument("nicho")
    ap.add_argument("--simular", action="store_true", help="muestra los enlaces sin registrarlos")
    args = ap.parse_args()
    r = enlazar(args.nicho, simular=args.simular)
    if r["error"]:
        print(f"[ENLAZAR] ⚠ {r['error']}")
        return
    for e in r["enlazados"]:
        print(f"[ENLAZAR] {e['session_id']}/{e['clip_id']} → {e['url']}" + (" (simulado)" if args.simular else ""))
    for a in r["ambiguos"]:
        print(f"[ENLAZAR] ? {a['video']['url']} coincide con {', '.join(a['candidatos'])}: pégalo a mano en la revisión")
    if not r["enlazados"] and not r["ambiguos"]:
        print("[ENLAZAR] Nada nuevo para enlazar.")


if __name__ == "__main__":
    main()
