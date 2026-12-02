"""
kick_vod.py — CLIP-93: directos grabados (VODs) de Kick con la API web actual.

En noviembre de 2026 Kick cambió cómo sirve sus directos grabados y el extractor de yt-dlp dejó de funcionar
(`api/v1/video/<uuid>` responde 405; con yt-dlp 2026.10.21, NOT_FOUND). Lo que hace hoy la página de Kick:

1. `GET  kick.com/api/v2/channels/<slug>`             → id numérico del canal (sigue igual).
2. `GET  web.kick.com/api/v1/channels/<id>/videos`    → directos grabados con su **id nuevo** (formato `01a2…`),
   título, inicio, duración en segundos y cuándo los borra Kick (`original_expires_at`, ~7 días).
3. `POST web.kick.com/api/v1/stream/<id>/playback`    → `playback_url.vod`: un `manifest.m3u8` (HLS) que yt-dlp o
   ffmpeg descargan directo.

Los enlaces viejos (`kick.com/<slug>/videos/<uuid viejo>`, de `api/v2/channels/<slug>/videos`) se traducen al id nuevo
por la hora de inicio del directo, que es la misma en las dos listas.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

API_V2 = "https://kick.com/api/v2/channels"
API_WEB = "https://web.kick.com/api/v1"
CABECERAS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/156 Safari/537.36",
    "Accept": "application/json",
    "Origin": "https://kick.com",
    "Referer": "https://kick.com/",
}
TOLERANCIA_INICIO_S = 120       # las dos listas dan la misma hora de inicio; margen por redondeos


class KickError(RuntimeError):
    """Error explicable al operador (directo borrado, Kick no responde...)."""


# ── Puro ────────────────────────────────────────────────────

def es_vod(url: str) -> tuple[str, str] | None:
    """`https://kick.com/<slug>/videos/<id>` → (slug, id); otra cosa → None."""
    m = re.search(r"kick\.com/([A-Za-z0-9_-]+)/videos/([0-9a-fA-F-]{20,})", url or "")
    return (m.group(1).lower(), m.group(2).lower()) if m else None


def _fecha(valor) -> datetime | None:
    if not valor:
        return None
    try:
        d = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def parsear_videos(slug: str, items: list[dict]) -> list[dict]:
    """Respuesta de web.kick.com/api/v1/channels/<id>/videos → videos (solo los ya terminados y públicos)."""
    videos = []
    for v in items or []:
        if not v.get("id") or v.get("is_live") or (v.get("status") or "public") != "public":
            continue
        videos.append({
            "id": v["id"],
            "titulo": v.get("title") or "Directo grabado",
            "descripcion": "",
            "publicado": _fecha(v.get("start_time")),
            "url": f"https://kick.com/{slug}/videos/{v['id']}",
            "duracion_s": int(v.get("duration") or 0),
            "expira": _fecha(v.get("original_expires_at")),
            "miniatura": (v.get("thumbnail") or {}).get("src"),
        })
    return videos


def traducir_id(viejo_inicio: datetime | None, nuevos: list[dict]) -> str | None:
    """Id nuevo del directo que empezó a `viejo_inicio` (el de la lista vieja), o None si ya no está."""
    if not viejo_inicio:
        return None
    candidatos = [(abs((v["publicado"] - viejo_inicio).total_seconds()), v["id"]) for v in nuevos if v["publicado"]]
    candidatos = [c for c in candidatos if c[0] <= TOLERANCIA_INICIO_S]
    return min(candidatos)[1] if candidatos else None


def cuerpo_playback(slug: str, video_id: str) -> dict:
    """Lo que manda el reproductor web de Kick al pedir la reproducción (sin SDKs de anuncios ni de métricas)."""
    sin_sdk = {"sdk_available": False}
    return {
        "video_player": {
            "player": {"player_name": "web", "player_version": "web", "player_software": "IVS Player",
                       "player_software_version": "1.56.2"},
            "mux_sdk": sin_sdk, "pal_sdk": {"sdk_available": False, "nonce": ""},
            "datazoom_sdk": {"sdk_available": False, "datazoom_sdk_version": "", "om_sdk_version": ""},
            "google_ads_sdk": sin_sdk, "ima_sdk": sin_sdk,
        },
        "video_session": {"page_type": "video", "player_remote_played": False, "enable_sampling": False,
                          "url_path": f"{slug}/videos/{video_id}", "autoplay_behaviour": "auto", "play_muted": True,
                          "viewer_connection_type": ""},
        "user_session": {"session_id": str(uuid.uuid4()), "player_device_id": str(uuid.uuid4()),
                         "browser_lang": "es", "non_personalised_ads": True, "gdpr": 0},
    }


# ── Red ─────────────────────────────────────────────────────

def _pedir(url: str, cuerpo: dict | None = None):
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    cabeceras = {**CABECERAS, **({"Content-Type": "application/json"} if datos else {})}
    req = urllib.request.Request(url, data=datos, headers=cabeceras, method="POST" if datos else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise KickError(f"Kick respondió HTTP {e.code} en {url.split('?')[0]}") from e
    except Exception as e:  # noqa: BLE001 — API no oficial: puede cambiar o bloquearse
        raise KickError(f"Kick no respondió ({str(e)[:100]})") from e


def canal(slug: str) -> dict:
    datos = _pedir(f"{API_V2}/{slug}")
    if not isinstance(datos, dict) or not datos.get("id"):
        raise KickError(f"no existe el canal de Kick «{slug}»")
    return datos


def videos(slug: str) -> list[dict]:
    datos = _pedir(f"{API_WEB}/channels/{canal(slug)['id']}/videos")
    return parsear_videos(slug, (datos or {}).get("data") if isinstance(datos, dict) else datos)


def resolver(slug: str, video_id: str) -> dict:
    """El directo (formato nuevo) que corresponde a `video_id`, sea id nuevo o viejo. KickError si Kick ya lo borró."""
    nuevos = videos(slug)
    por_id = {v["id"]: v for v in nuevos}
    if video_id in por_id:
        return por_id[video_id]
    viejos = _pedir(f"{API_V2}/{slug}/videos")
    viejos = viejos if isinstance(viejos, list) else (viejos or {}).get("data", [])
    inicio = next((_fecha(v.get("start_time")) for v in viejos or []
                   if (v.get("video") or {}).get("uuid") == video_id), None)
    nuevo = traducir_id(inicio, nuevos)
    if not nuevo:
        raise KickError("el directo ya no está en Kick (Kick borra los directos grabados a los ~7 días)")
    return por_id[nuevo]


def manifest(slug: str, video_id: str) -> str:
    """URL del manifest.m3u8 del directo grabado (vence en ~1 h: pedirla justo antes de descargar)."""
    datos = _pedir(f"{API_WEB}/stream/{video_id}/playback", cuerpo_playback(slug, video_id))
    url = ((datos or {}).get("playback_url") or {}).get("vod")
    if not url:
        raise KickError("Kick no devolvió el video de este directo grabado")
    return url


def preparar_descarga(url: str) -> tuple[str, dict]:
    """Para el pipeline: (url_descargable, metadata al estilo yt-dlp) de un enlace de directo grabado de Kick."""
    slug, video_id = es_vod(url)
    v = resolver(slug, video_id)
    meta = {
        "id": v["id"], "title": v["titulo"], "fulltitle": v["titulo"], "uploader": slug, "channel": slug,
        "duration": v["duracion_s"], "thumbnail": v.get("miniatura"), "webpage_url": v["url"],
        "extractor": "kick_vod_clipeo", "timestamp": v["publicado"].timestamp() if v["publicado"] else None,
    }
    return manifest(slug, v["id"]), meta
