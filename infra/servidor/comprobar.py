"""
comprobar.py — CLIP-173: corta un clip de prueba en esta máquina y revisa el resultado.

    .venv/bin/python infra/servidor/comprobar.py [carpeta_de_salida]

Usa el mismo camino que un clip de verdad (`cortar_item`) con un video inventado: título con tildes y emoji, sello del
cliente y acercamiento. Deja el clip y un cuadro para mirarlo. No usa IA ni toca sesiones.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "legacy"))


def main() -> int:
    from edicion_video import agent4_video_cutter as a4

    salida = Path(sys.argv[1] if len(sys.argv) > 1 else "comprobacion").resolve()
    salida.mkdir(parents=True, exist_ok=True)
    video, clip = salida / "origen.mp4", salida / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=30",
                    "-f", "lavfi", "-i", "sine=f=440:d=30", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(video)], check=True)
    item = {"rango_original": {"inicio": "00:00:05", "fin": "00:00:20", "duracion_segundos": 15, "momento_enfasis_seg": 6},
            "texto_linea1": "¿Mañana subirá el dólar? 😱", "texto_linea2": "El Tío Yolu lo explicó así 🔥"}
    t = time.monotonic()
    ok, meta = a4.cortar_item(item, video, clip, salida, nicho="tio_yolu")
    tardo = time.monotonic() - t
    if not ok:
        print("FALLA: no se pudo cortar el clip")
        return 1
    datos = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                                       "-of", "json", str(clip)], check=True, capture_output=True, text=True).stdout)
    medidas = [(s["width"], s["height"]) for s in datos["streams"] if s["codec_type"] == "video"]
    herramientas = meta.get("herramientas") or []
    fallas = [texto for mal, texto in (
        (medidas != [(1080, 1920)], f"medidas {medidas}"),
        (not any(s["codec_type"] == "audio" for s in datos["streams"]), "sin audio"),
        (abs(float(datos["format"]["duration"]) - 15) > 1, f"dura {datos['format']['duration']} s"),
        (not any(h.startswith("titulo") for h in herramientas), f"sin título de marca: {herramientas}"),
    ) if mal]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1.5", "-i", str(clip), "-frames:v", "1", str(salida / "cuadro.png")], check=True)
    print(f"{'FALLA: ' + '; '.join(fallas) if fallas else 'Clip OK'} · {tardo:.1f} s · herramientas: {herramientas} · "
          f"avisos: {[h['codigo'] for h in meta.get('control_calidad', [])]}")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
