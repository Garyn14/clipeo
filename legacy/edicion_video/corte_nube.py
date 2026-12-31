"""
corte_nube.py — CLIP-175: la parte de corte_remoto.py que corre DENTRO de Lambda.

    python -m edicion_video.corte_nube <trabajo.json>    (lo lanza infra/aws/funciones/editar/app.py)

Llama a cortar_item, el mismo de siempre, y deja `resultado.json` junto al trabajo.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path


def main(ruta: str) -> int:
    d = json.loads(Path(ruta).read_text(encoding="utf-8"))
    video, t = Path(d["video"]), time.time()
    from edicion_video import agent4_video_cutter as a4
    if d["modo"] == "logo":
        from edicion_video import logo_ajeno
        v = a4._detect_video_info(video)
        logo_ajeno.buscar(video, a4._duracion_video(video), v["width"], v["height"], carpeta=Path(ruta).parent)
        r = {"logo": json.loads((Path(ruta).parent / "logo_ajeno.json").read_text(encoding="utf-8"))[video.name]}
    else:
        ok, meta = a4.cortar_item(d["item"], video, Path(d["clip"]), Path(d["carpeta"]), nicho=d["nicho"],
                                  estilo_titulo=d["estilo_titulo"], remoto=False)
        r = {"ok": bool(ok), "meta": meta}
    r["corte_s"] = round(time.time() - t, 1)
    (Path(ruta).parent / "resultado.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1]))
