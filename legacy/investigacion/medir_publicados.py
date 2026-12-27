"""
medir_publicados.py — CLIP-48 (Q5): mide cómo les va a los clips que publicó Clipeo, en TikTok y YouTube Shorts.

    python -m investigacion.medir_publicados zapatillas_peru

Fuentes de lo publicado:
  - TikTok: los links pegados en la revisión (`investigacion/<nicho>/publicados.jsonl`, CLIP-33);
  - YouTube: los videos que subió el motor de publicación (`publicaciones.publish_id` en la base de publicación).
Métricas públicas con yt-dlp (sin cuenta ni API de pago). Cada medición se agrega a
`investigacion/<nicho>/metricas_publicados.jsonl` con el tipo del juez y la variante de título del clip, para que
`investigacion.aprendizaje` (CLIP-49) cruce rendimiento con criterio. Correr en la laptop.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from investigacion import comun

LEGACY = Path(__file__).resolve().parent.parent


def _stream_data() -> Path:
    # CLIP-69: la configuración central (CLIP-54) lee el .env de la raíz; antes este comando ignoraba el .env
    from core.config_local import ruta
    raiz = LEGACY.parent / "stream_data"
    return ruta("CLIPEO_STREAM_DATA", raiz if raiz.exists() else LEGACY / "stream_data")


def _base_publicacion() -> Path:
    # Antes miraba legacy/backend/publicacion.db (una base vieja) si no había PUBLICACION_DB en el entorno
    from core.config_local import ruta
    return ruta("PUBLICACION_DB", LEGACY.parent / "data" / "publicacion.db")


def publicados(nicho: str, base: Path | None = None) -> list[dict]:
    """[{plataforma, clave, url}] sin repetir (el último link pegado por clip y plataforma gana)."""
    vistos: dict[tuple, dict] = {}
    archivo = comun.carpeta_nicho(nicho) / "publicados.jsonl"
    if archivo.exists():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                r = json.loads(linea)
                clave = f"{r['session_id']}/{r['clip_id']}"
                vistos[(r.get("plataforma", "tiktok"), clave)] = {"plataforma": r.get("plataforma", "tiktok"),
                                                                  "clave": clave, "url": r["url"]}
    base = base or _base_publicacion()
    if base.exists():
        conn = sqlite3.connect(str(base))
        try:
            for sid, clip, vid in conn.execute(
                    "SELECT session_id, clip_id, publish_id FROM publicaciones WHERE plataforma='youtube' AND nicho=? "
                    "AND estado='en_bandeja' AND publish_id IS NOT NULL", (nicho,)):
                vistos[("youtube", f"{sid}/{clip}")] = {"plataforma": "youtube", "clave": f"{sid}/{clip}",
                                                        "url": f"https://www.youtube.com/shorts/{vid}"}
        finally:
            conn.close()
    return list(vistos.values())


def con_prioridad(nicho: str, base: Path | None = None) -> set[tuple[str, str]]:
    """CLIP-127: {(plataforma, clave)} de lo que salió al inicio de la cola por ser un tema del momento."""
    base = base or _base_publicacion()
    if not base.exists():
        return set()
    conn = sqlite3.connect(str(base))
    try:
        return {(p, f"{s}/{c}") for p, s, c in conn.execute(
            "SELECT plataforma, session_id, clip_id FROM publicaciones WHERE nicho = ? AND estado = 'en_bandeja' "
            "AND prioridad_hasta IS NOT NULL", (nicho,))}
    except sqlite3.OperationalError:   # base anterior a CLIP-127
        return set()
    finally:
        conn.close()


def comparar_prioridad(filas: list[dict]) -> dict[str, dict]:
    """CLIP-127: por plataforma, mediana de vistas cerca de las 48 h (la medición entre 1 y 4 días más próxima a 2)
    de los clips que salieron primero y del resto. Solo plataformas con al menos uno que salió primero."""
    cerca: dict[tuple, dict] = {}
    for f in filas:
        edad = f.get("edad_dias")
        if edad is None or not 1 <= edad <= 4 or f.get("vistas") is None:
            continue
        clave = (f["plataforma"], f["clave"])
        if clave not in cerca or abs(edad - 2) < abs(cerca[clave]["edad_dias"] - 2):
            cerca[clave] = f
    salida = {}
    for plataforma in sorted({p for p, _ in cerca}):
        grupo = [f for (p, _), f in cerca.items() if p == plataforma]
        primeros = [f["vistas"] for f in grupo if f.get("primero")]
        resto = [f["vistas"] for f in grupo if not f.get("primero")]
        if primeros:
            salida[plataforma] = {"primeros": len(primeros), "mediana_primeros": median(primeros),
                                  "resto": len(resto), "mediana_resto": median(resto) if resto else None}
    return salida


def _contexto_clip(clave: str, stream_data: Path) -> dict:
    """Tipo y fuerza del juez y variante de título del clip (para cruzar rendimiento con criterio)."""
    sesion, clip = clave.split("/", 1)
    salida = {}
    try:
        meta = json.loads((stream_data / sesion / "clips" / f"{clip}.json").read_text(encoding="utf-8"))
        salida["estilo_titulo"] = meta.get("estilo_titulo")
        if meta.get("herramientas"):   # V3: para comparar clips con y sin cada herramienta
            salida["herramientas"] = meta["herramientas"]
        if meta.get("logo_difuminado"):   # CLIP-145
            salida["logo_difuminado"] = True
        salida["medios"] = bool(meta.get("fuente"))
    except (OSError, json.JSONDecodeError):
        pass
    try:
        for c in json.loads((stream_data / sesion / "contenido_final.json").read_text(encoding="utf-8"))["contenido"]:
            if c.get("clip_id") == clip:
                juez = c.get("juez") or {}
                salida.update(tipo=juez.get("tipo"), fuerza=juez.get("fuerza"), comercial=juez.get("comercial"),
                              titulo=" / ".join(x for x in (c.get("texto_linea1"), c.get("texto_linea2")) if x))
    except (OSError, json.JSONDecodeError, KeyError):
        pass
    return salida


def metricas(url: str) -> dict | None:
    r = subprocess.run(["yt-dlp", "--dump-json", "--skip-download", "--no-warnings", url],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    try:
        d = json.loads(r.stdout.splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        return None
    ts = d.get("timestamp")
    edad = (datetime.now(timezone.utc).timestamp() - ts) / 86400 if ts else None
    return {"vistas": d.get("view_count"), "likes": d.get("like_count"), "comentarios": d.get("comment_count"),
            "edad_dias": round(edad, 2) if edad is not None else None}


def fila(p: dict, m: dict, stream_data: Path, primeros: set[tuple[str, str]], hito: int | None = None) -> dict:
    """Una medición lista para guardar. `hito` (2 o 7 días) solo en las automáticas (CLIP-157)."""
    return {"medido": datetime.now().isoformat(timespec="seconds"),
            **{k: p[k] for k in ("plataforma", "clave", "url")}, **m, **_contexto_clip(p["clave"], stream_data),
            **({"primero": True} if (p["plataforma"], p["clave"]) in primeros else {}),
            **({"hito": hito} if hito else {})}


def guardar(nicho: str, filas: list[dict]) -> None:
    archivo = comun.carpeta_nicho(nicho) / "metricas_publicados.jsonl"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    with archivo.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in filas))


def medir(nicho: str, stream_data: Path | None = None, base: Path | None = None) -> list[dict]:
    stream_data = stream_data or _stream_data()
    try:   # CLIP-69: antes de medir, enlazar solos los videos que el operador publicó desde la app
        from investigacion.enlazar_tiktok import enlazar
        r = enlazar(nicho, base=base)
        for e in r["enlazados"]:
            print(f"[MEDIR] enlazado solo: {e['session_id']}/{e['clip_id']} → {e['url']}")
        for a in r["ambiguos"]:
            print(f"[MEDIR] ? {a['video']['url']} coincide con varios clips: pégalo a mano en la revisión")
        if r["error"]:
            print(f"[MEDIR] ⚠ enlace automático: {r['error']}")
    except Exception as e:  # noqa: BLE001
        print(f"[MEDIR] ⚠ enlace automático falló: {e}")
    filas = []
    primeros = con_prioridad(nicho, base)
    for p in publicados(nicho, base):
        m = metricas(p["url"])
        if m is None:
            continue
        filas.append(fila(p, m, stream_data, primeros))
    if filas:
        guardar(nicho, filas)
    return filas


def main() -> None:
    ap = argparse.ArgumentParser(description="CLIP-48: métricas de los clips publicados (TikTok y YouTube)")
    ap.add_argument("nicho")
    args = ap.parse_args()
    filas = medir(args.nicho)
    if not filas:
        print("[MEDIR] No hay clips publicados para medir (pega los links de TikTok en la revisión).")
        return
    for plataforma in ("tiktok", "youtube"):
        grupo = [f for f in filas if f["plataforma"] == plataforma]
        if not grupo:
            continue
        vistas = [f["vistas"] or 0 for f in grupo]
        print(f"\n[MEDIR] {plataforma}: {len(grupo)} clip(s) · mediana {median(vistas):,.0f} vistas")
        for f in sorted(grupo, key=lambda x: -(x["vistas"] or 0)):
            print(f"  {f['vistas'] or 0:>9,}  {f.get('edad_dias') or 0:5.1f} d  [{f.get('tipo') or '?'}]  "
                  f"{(f.get('titulo') or f['clave'])[:60]}")
    historial = comun.carpeta_nicho(args.nicho) / "metricas_publicados.jsonl"
    todas = [json.loads(x) for x in historial.read_text(encoding="utf-8").splitlines() if x.strip()]
    for plataforma, r in comparar_prioridad(todas).items():
        print(f"\n[MEDIR] {plataforma} a las 48 h · salieron primero ({r['primeros']}): {r['mediana_primeros']:,.0f} vistas · "
              f"resto ({r['resto']}): {r['mediana_resto'] or 0:,.0f}")
    print(f"\n[MEDIR] → {comun.carpeta_nicho(args.nicho) / 'metricas_publicados.jsonl'}")


if __name__ == "__main__":
    main()
