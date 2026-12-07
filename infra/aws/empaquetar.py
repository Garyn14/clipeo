"""
empaquetar.py — Arma infra/aws/.build/ (el código de las Lambdas) sin Docker ni Python 3.13 local.

Copia las funciones (clipeo_nube/) y, del backend de la PC, el publicador que se reutiliza tal cual
(app/publicacion/base.py, horarios.py y los publicadores facebook/tiktok/youtube); instala `requests` y
`tzdata` (zona de Lima para horarios.py) para Linux arm64 / Python 3.13 con ruedas binarias. boto3 ya viene
en el runtime de Lambda.

Uso:  python infra/aws/empaquetar.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
BUILD = AQUI / ".build"
BACKEND = RAIZ / "legacy" / "backend" / "app" / "publicacion"
DEPENDENCIAS = ["requests", "tzdata"]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir()
    shutil.copytree(AQUI / "funciones" / "clipeo_nube", BUILD / "clipeo_nube",
                    ignore=shutil.ignore_patterns("__pycache__"))
    destino = BUILD / "app" / "publicacion"
    destino.mkdir(parents=True)
    (BUILD / "app" / "__init__.py").write_text("", encoding="utf-8")
    (destino / "__init__.py").write_text("", encoding="utf-8")
    for nombre in ("base.py", "horarios.py", "facebook.py", "tiktok.py", "youtube.py"):
        shutil.copy2(BACKEND / nombre, destino / nombre)
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(BUILD),
                    "--platform", "manylinux2014_aarch64", "--python-version", "3.13", "--implementation", "cp",
                    "--only-binary=:all:", "--upgrade", *DEPENDENCIAS], check=True)
    print(f"listo: {BUILD}")


if __name__ == "__main__":
    main()
