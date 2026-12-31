"""
empaquetar.py — Arma infra/aws/.build/ (el código de las Lambdas) sin Docker ni Python 3.13 local.

Copia las funciones (clipeo_nube/) y, del backend de la PC, el publicador que se reutiliza tal cual
(app/publicacion/base.py, horarios.py y los publicadores facebook/tiktok/youtube); instala `requests` y
`tzdata` (zona de Lima para horarios.py) para Linux arm64 / Python 3.13 con ruedas binarias. boto3 ya viene
en el runtime de Lambda.

CLIP-118: arma aparte infra/aws/.build_vigia/ (Lambda clipeo-vigia): clipeo_nube/ + `curl_cffi` (suplantación de
Chrome para la api-live de TikTok). Va en su propio paquete para no engordar las otras funciones.

Uso:  python infra/aws/empaquetar.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
BUILD = AQUI / ".build"
BUILD_VIGIA = AQUI / ".build_vigia"
BACKEND = RAIZ / "legacy" / "backend" / "app" / "publicacion"
DEPENDENCIAS = ["requests", "tzdata"]
DEPENDENCIAS_VIGIA = ["curl_cffi"]


def _instalar(destino: Path, paquetes: list[str]) -> None:
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(destino),
                    "--platform", "manylinux2014_aarch64", "--python-version", "3.13", "--implementation", "cp",
                    "--only-binary=:all:", "--upgrade", *paquetes], check=True)


def copiar_codigo(build: Path) -> None:
    """El código propio del paquete, sin las librerías."""
    if build.exists():
        shutil.rmtree(build)
    build.mkdir()
    shutil.copytree(AQUI / "funciones" / "clipeo_nube", build / "clipeo_nube",
                    ignore=shutil.ignore_patterns("__pycache__"))
    destino = build / "app" / "publicacion"
    destino.mkdir(parents=True)
    (build / "app" / "__init__.py").write_text("", encoding="utf-8")
    (destino / "__init__.py").write_text("", encoding="utf-8")
    for nombre in ("base.py", "horarios.py", "facebook.py", "tiktok.py", "youtube.py"):
        shutil.copy2(BACKEND / nombre, destino / nombre)
    (build / "core").mkdir()      # CLIP-176: lo usa youtube.py desde CLIP-173
    for nombre in ("__init__.py", "config_local.py"):
        shutil.copy2(RAIZ / "legacy" / "core" / nombre, build / "core" / nombre)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    copiar_codigo(BUILD)
    _instalar(BUILD, DEPENDENCIAS)
    if BUILD_VIGIA.exists():
        shutil.rmtree(BUILD_VIGIA)
    BUILD_VIGIA.mkdir()
    shutil.copytree(AQUI / "funciones" / "clipeo_nube", BUILD_VIGIA / "clipeo_nube",
                    ignore=shutil.ignore_patterns("__pycache__"))
    _instalar(BUILD_VIGIA, DEPENDENCIAS_VIGIA)
    print(f"listo: {BUILD} y {BUILD_VIGIA}")


if __name__ == "__main__":
    main()
