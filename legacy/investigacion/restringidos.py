"""
restringidos.py — CLIP-169: clips que TikTok no recomienda en "Para ti".

    python -m investigacion.restringidos tio_yolu revision.csv --cuenta Yolu --fecha 2026-12-30

Ese dato solo se ve a mano en TikTok Studio. Este comando importa la revisión (CSV con `url`, `restringido` si/no y,
si están, `cuenta` y `motivo`) a `investigacion/<nicho>/restringidos.jsonl`. Se guarda también lo revisado que está
libre, para saber qué falta revisar. Por video vale la revisión más reciente: si TikTok libera un clip, vuelve a contar.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

from investigacion import comun


def id_video(url: str | None) -> str | None:
    """Id numérico de un video de TikTok (el mismo link puede venir con parámetros). Puro."""
    m = re.search(r"/(?:video|photo)/(\d+)", url or "")
    return m.group(1) if m else None


def _archivo(nicho: str) -> Path:
    return comun.carpeta_nicho(nicho) / "restringidos.jsonl"


def cargar(nicho: str) -> dict[str, bool]:
    """{id de video: ¿está frenado?} según la última revisión; vacío si nunca se importó una."""
    archivo = _archivo(nicho)
    if not archivo.exists():
        return {}
    filas = [json.loads(l) for l in archivo.read_text(encoding="utf-8").splitlines() if l.strip()]
    filas.sort(key=lambda f: f["revisado"])   # estable: el mismo día gana la última importada
    return {f["video"]: f["restringido"] for f in filas}


def leer_csv(ruta: Path, fecha: str, cuenta: str | None = None) -> list[dict]:
    """Filas listas para guardar. Falla si un valor no es si/no: adivinar aquí falsearía la medición."""
    filas = []
    with Path(ruta).open(encoding="utf-8-sig", newline="") as f:
        for n, r in enumerate(csv.DictReader(f), start=2):
            if cuenta and (r.get("cuenta") or "").strip().lower() != cuenta.lower():
                continue
            video = id_video(r.get("url"))
            valor = (r.get("restringido") or "").strip().lower().replace("í", "i")
            if not video or valor not in ("si", "no"):
                raise ValueError(f"línea {n}: se esperaba un link de TikTok y `restringido` si/no")
            filas.append({"revisado": fecha, "video": video, "restringido": valor == "si",
                          "motivo": (r.get("motivo") or "").strip() or None})
    return filas


def importar(nicho: str, filas: list[dict]) -> None:
    archivo = _archivo(nicho)
    archivo.parent.mkdir(parents=True, exist_ok=True)
    with archivo.open("a", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in filas)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="CLIP-169: importar la revisión de clips frenados por TikTok")
    ap.add_argument("nicho")
    ap.add_argument("csv", type=Path)
    ap.add_argument("--cuenta", help="solo las filas de esta `cuenta` (si el CSV trae varios clientes)")
    ap.add_argument("--fecha", type=date.fromisoformat, default=date.today(), help="día de la revisión (AAAA-MM-DD)")
    args = ap.parse_args()
    if not comun.carpeta_nicho(args.nicho).is_dir():
        ap.error(f"no existe el cliente «{args.nicho}»")
    try:
        filas = leer_csv(args.csv, args.fecha.isoformat(), args.cuenta)
    except (OSError, ValueError) as e:
        ap.error(str(e))
    if not filas:
        ap.error("el CSV no tiene filas para esa cuenta")
    importar(args.nicho, filas)
    print(f"[RESTRINGIDOS] {args.nicho}: {len(filas)} revisados, {sum(f['restringido'] for f in filas)} frenados.")


if __name__ == "__main__":
    main()
