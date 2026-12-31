"""
secretos.py — CLIP-174: trae las llaves de Claude y Groq desde AWS (cifradas en SSM) al arrancar el servicio.
CLIP-180: también las de las apps de TikTok, YouTube y Facebook, para reconectar cuentas desde la nube.

Lo corre systemd como root antes del panel. Las deja en /run (memoria: desaparece al apagar), legibles solo por root; nunca en el
disco ni en los mensajes. Si falta alguna, el panel arranca igual y avisa en su pantalla. Fuera de AWS no hace nada.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

DESTINO = Path("/run/clipeo-secretos.env")
LLAVES = {"/clipeo/apps/claude": "CLAUDE_CODE_OAUTH_TOKEN", "/clipeo/apps/groq": "GROQ_API_KEY"}
APPS = {"/clipeo/apps/tiktok": {"client_key": "TIKTOK_CLIENT_KEY", "client_secret": "TIKTOK_CLIENT_SECRET", "redirect_uri": "TIKTOK_REDIRECT_URI"},
        "/clipeo/apps/youtube": {"client_id": "YOUTUBE_CLIENT_ID", "client_secret": "YOUTUBE_CLIENT_SECRET"},
        "/clipeo/apps/facebook": {"app_id": "FACEBOOK_APP_ID", "app_secret": "FACEBOOK_APP_SECRET", "config_id": "FACEBOOK_CONFIG_ID"}}
REGION = "us-east-2"


def lineas(valores: dict[str, str]) -> str:
    """Formato de EnvironmentFile. Una llave con espacios o comillas no es una llave: se descarta antes que romper el archivo."""
    pares = []
    for n, v in valores.items():
        if n in LLAVES:
            pares.append((LLAVES[n], v))
            continue
        try:
            datos = json.loads(v)
            pares += [(clave, str(datos.get(campo) or "")) for campo, clave in APPS[n].items()]
        except (ValueError, AttributeError):
            continue
    return "".join(f"{k}={v.strip()}\n" for k, v in pares if v.strip() and not any(c.isspace() or c in "\"'\\" for c in v.strip()))


def main() -> int:
    DESTINO.unlink(missing_ok=True)
    try:
        import boto3
        from botocore.config import Config
        ssm = boto3.client("ssm", region_name=REGION, config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3}))
    except Exception as e:   # noqa: BLE001 — sin llaves el panel tiene que arrancar igual
        print(f"Sin llaves de AWS ({type(e).__name__})")
        return 0
    valores = {}
    for grupo in (LLAVES, APPS):      # por separado: sin permiso para las apps, Claude y Groq llegan igual
        try:
            r = ssm.get_parameters(Names=list(grupo), WithDecryption=True)
            valores.update({p["Name"]: p["Value"] for p in r["Parameters"]})
        except Exception as e:   # noqa: BLE001
            print(f"Sin llaves de {'las apps' if grupo is APPS else 'Claude y Groq'} ({type(e).__name__})")
    texto = lineas(valores)
    if not texto:
        return 0
    fd = os.open(DESTINO, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    print("Llaves cargadas:", ", ".join(l.split("=")[0] for l in texto.splitlines()) or "ninguna")
    return 0


if __name__ == "__main__":
    sys.exit(main())
