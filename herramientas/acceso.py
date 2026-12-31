"""
acceso.py — CLIP-172: elegir o cambiar el usuario y la contraseña del panel.

    python -m herramientas.acceso      # desde la raíz del repo, en la máquina donde corre Clipeo

La contraseña no se ve al escribirla ni se guarda: solo su huella. Cambiarla cierra todas las sesiones abiertas.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "legacy" / "backend"))


def main() -> int:
    from app.services import acceso
    print("Acceso al panel de Clipeo" + (" (ya hay uno: se va a cambiar)" if acceso.ARCHIVO.exists() else ""))
    try:
        usuario = input("Usuario: ")
        clave = getpass.getpass(f"Contraseña (mínimo {acceso.CLAVE_MIN} caracteres, no se ve al escribir): ")
        if clave != getpass.getpass("Repítela: "):
            print("No coinciden: no se cambió nada.")
            return 1
        acceso.fijar(usuario, clave)
    except (EOFError, KeyboardInterrupt):
        print("\nCancelado: no se cambió nada.")
        return 1
    except ValueError as e:
        print(f"{e} No se cambió nada.")
        return 1
    print("Listo. Entra al panel con ese usuario y contraseña; las sesiones anteriores quedaron cerradas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
