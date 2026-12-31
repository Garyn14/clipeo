"""
secretos.py — CLIP-174: trae las llaves de Claude y Groq desde AWS (cifradas en SSM) al arrancar el servicio.

Lo corre systemd como root antes del panel. Las deja en /run (memoria: desaparece al apagar), legibles solo por root; nunca en el
disco ni en los mensajes. Si falta alguna, el panel arranca igual y avisa en su pantalla. Fuera de AWS no hace nada.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

DESTINO = Path("/run/clipeo-secretos.env")
LLAVES = {"/clipeo/apps/claude": "CLAUDE_CODE_OAUTH_TOKEN", "/clipeo/apps/groq": "GROQ_API_KEY"}
REGION = "us-east-2"


def lineas(valores: dict[str, str]) -> str:
    """Formato de EnvironmentFile. Una llave con espacios o comillas no es una llave: se descarta antes que romper el archivo."""
    return "".join(f"{LLAVES[n]}={v.strip()}\n" for n, v in valores.items()
                   if v.strip() and not any(c.isspace() or c in "\"'\\" for c in v.strip()))


def main() -> int:
    DESTINO.unlink(missing_ok=True)
    try:
        import boto3
        from botocore.config import Config
        r = boto3.client("ssm", region_name=REGION, config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3})) \
            .get_parameters(Names=list(LLAVES), WithDecryption=True)
    except Exception as e:   # noqa: BLE001 — sin llaves el panel tiene que arrancar igual
        print(f"Sin llaves de AWS ({type(e).__name__})")
        return 0
    texto = lineas({p["Name"]: p["Value"] for p in r["Parameters"]})
    fd = os.open(DESTINO, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    print("Llaves cargadas:", ", ".join(l.split("=")[0] for l in texto.splitlines()) or "ninguna")
    return 0


if __name__ == "__main__":
    sys.exit(main())
