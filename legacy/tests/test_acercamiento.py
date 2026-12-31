"""CLIP-171: el acercamiento va al centro. Se mide con FFmpeg de verdad: el error dependía de su versión."""
import shutil
import subprocess

import pytest

from core.utils import setup_ffmpeg_path
from edicion_video import encuadre, imagen_abajo
from edicion_video.agent4_video_cutter import _build_vf_zoom

setup_ffmpeg_path()
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
PUNTO = "drawbox=x={x}:y={y}:w=8:h=8:color=white:t=fill"


def _punto(grafo: str, ancho: int, alto: int, t: float) -> tuple[float, float]:
    """Centro del punto blanco en el segundo t (lo anterior también se procesa: el error era del cuadro a cuadro)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-filter_complex", f"{grafo},trim=start={t},format=gray[o]", "-map", "[o]",
                        "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, stdin=subprocess.DEVNULL)
    assert len(r.stdout) == ancho * alto, r.stderr.decode(errors="replace")[-400:]
    m = [i for i, v in enumerate(r.stdout) if v > 170]
    return sum(i % ancho for i in m) / len(m), sum(i // ancho for i in m) / len(m)


@pytest.mark.parametrize("t", [0, 1.5, 6])   # antes, durante y después
def test_momento_fuerte_centrado(t):
    fuente = f"color=black:s=360x640:r=10:d=7,{PUNTO.format(x=176, y=316)}"
    x, y = _punto(f"{fuente},{_build_vf_zoom(1.5, 360, 640)}", 360, 640, t)
    assert abs(x - 179.5) <= 3 and abs(y - 319.5) <= 3


@pytest.mark.parametrize("t", [0, 2.5, 4.5])
def test_encuadre_que_sigue_caras_centrado(t):
    ancho, alto = 1280, 720
    cw = encuadre.ancho_recorte(alto)
    x0 = (ancho - cw) // 2
    fuente = f"color=black:s={ancho}x{alto}:r=10:d=5,{PUNTO.format(x=x0 + cw // 2 - 4, y=356)}"
    x, y = _punto(f"{fuente},{encuadre.filtro([(0.0, x0)], [(1.0, 4.0)], alto)}", 1080, 1920, t)
    assert abs(x - 540) <= 6 and abs(y - 960) <= 6


def test_foto_de_abajo_centrada():
    """El acercamiento lento de la foto usa el mismo recorte."""
    alto = imagen_abajo.PANEL_ALTO
    z = f"(1+{imagen_abajo.ACERCAMIENTO}*min(t/2\\,1))"
    fuente = f"color=black:s=1080x{alto}:r=10:d=3,{PUNTO.format(x=536, y=alto // 2 - 4)}"
    x, y = _punto(f"{fuente},{encuadre.acercar(1080, alto, z)}", 1080, alto, 2.5)
    assert abs(x - 540) <= 4 and abs(y - alto / 2) <= 4
