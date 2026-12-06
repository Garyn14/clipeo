"""Permite ejecutar los tests del piloto desde la raíz del repo (`pytest legacy/tests`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytest


@pytest.fixture(autouse=True)
def _sin_red_para_duraciones(monkeypatch):
    """CLIP-107: "Buscar ahora" pide la ficha de cada candidato nuevo de YouTube (yt-dlp, red). En los tests nunca:
    quien quiera probarlo pasa `duracion=` a `ejecutar` o prueba `YouTube.duracion` con su propio falso."""
    from investigacion import fuentes_estaticas
    monkeypatch.setattr(fuentes_estaticas, "duracion_de", lambda canal, video: None)
