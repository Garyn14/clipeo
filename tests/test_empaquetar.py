"""CLIP-176: el paquete de las Lambdas se arma con archivos sueltos de la PC; si uno empieza a usar otro, tiene que ir también."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("modulo", ["clipeo_nube.publicador", "clipeo_nube.api", "clipeo_nube.grabador", "clipeo_nube.vigia",
                                    "app.publicacion.facebook", "app.publicacion.tiktok", "app.publicacion.youtube"])
def test_el_paquete_se_basta_solo(tmp_path, modulo):
    pytest.importorskip("boto3")
    sys.path.insert(0, str(RAIZ / "infra" / "aws"))
    import empaquetar
    empaquetar.copiar_codigo(tmp_path / "p")
    entorno = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    entorno.update(CLIPEO_TABLA="x", CLIPEO_BUCKET="x", AWS_DEFAULT_REGION="us-east-2")
    r = subprocess.run([sys.executable, "-c", f"import {modulo} as m; print(m.__file__)"], cwd=tmp_path / "p", env=entorno,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-500:]
    assert str(tmp_path) in r.stdout
