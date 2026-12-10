"""
ai_client/alerta_sesion.py — CLIP-120: aviso por correo cuando Claude Code se queda sin sesión.

El 2026-12-09 y el 2026-12-10 la sesión de Claude Code venció ("OAuth session expired and could not be refreshed") y
el pipeline terminó con 0 clips sin que el operador se enterara. Ahora, cuando una llamada falla por falta de sesión,
se avisa por el canal de alertas de AWS (Lambda clipeo-api, acción "alerta" → SNS clipeo-alertas → correo).

- **Un aviso por episodio:** se marca en `~/.clipeo/alerta_sesion_claude.json`; la primera llamada que vuelve a
  funcionar borra la marca (`sesion_ok`). Si el episodio se alarga, se repite cada AI_ALERTA_SESION_HORAS (6 h).
- **Encendido** con AI_ALERTA_SESION=1, o por defecto cuando PUBLICACION_REMOTO=aws (la PC ya tiene la credencial
  limitada `clipeo-pc` que solo puede invocar clipeo-api).
- **Nunca lanza:** un aviso que falla no cambia el error del paso, que ya dice qué hacer.
- El texto viaja sin tokens: solo el mensaje de error de Claude Code y la ayuda.
"""

from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path

from dotenv import dotenv_values

from . import perfiles

FUNCION = "clipeo-api"
REGION = "us-east-2"
PERFIL_DEFAULT = "clipeo-pc"


def _opcion(clave: str, default: str = "") -> str:
    env = perfiles.ruta_env()
    valores = dotenv_values(str(env)) if env.exists() else {}
    return (os.environ.get(clave) or valores.get(clave) or default).strip()


def ruta_marca() -> Path:
    propia = os.environ.get("AI_ALERTA_SESION_MARCA", "").strip()
    return Path(propia) if propia else Path.home() / ".clipeo" / "alerta_sesion_claude.json"


def activa() -> bool:
    por_defecto = "1" if _opcion("PUBLICACION_REMOTO") == "aws" else "0"
    return _opcion("AI_ALERTA_SESION", por_defecto) == "1"


def _toca_avisar(ahora: float) -> bool:
    try:
        previo = json.loads(ruta_marca().read_text(encoding="utf-8")).get("avisado", 0)
    except (OSError, ValueError, AttributeError):
        return True
    horas = float(_opcion("AI_ALERTA_SESION_HORAS", "6") or 6)
    return ahora - float(previo or 0) >= horas * 3600


def _invocar(asunto: str, texto: str, cliente=None) -> bool:
    if cliente is None:
        import boto3
        cliente = boto3.Session(profile_name=_opcion("PUBLICACION_AWS_PERFIL", PERFIL_DEFAULT),
                                region_name=REGION).client("lambda")
    r = cliente.invoke(FunctionName=FUNCION, InvocationType="RequestResponse",
                       Payload=json.dumps({"accion": "alerta", "asunto": asunto, "texto": texto},
                                          ensure_ascii=False).encode())
    cuerpo = json.loads(r["Payload"].read() or b"{}")
    return not r.get("FunctionError") and bool(cuerpo.get("ok"))


def avisar(detalle: str, cliente=None) -> bool:
    """Manda el correo si toca (activo y sin aviso reciente en este episodio). Devuelve si se envió."""
    try:
        if not activa():
            return False
        ahora = time.time()
        if not _toca_avisar(ahora):
            return False
        equipo = socket.gethostname()
        texto = ("⚠️ Claude Code se quedó sin sesión en la PC de Clipeo: los pasos de IA del pipeline van a fallar "
                 "hasta que lo arregles.\n\n"
                 "Qué hacer (en una terminal nueva, no la del levantar):\n"
                 "  1. claude auth login   (entra con la cuenta Pro)\n"
                 "     o, para que no vuelva a pasar: claude setup-token y pega el token en el .env como "
                 "CLAUDE_CODE_OAUTH_TOKEN\n"
                 "  2. Reintenta el paso en el panel (Errores → Reintentar).\n\n"
                 f"Equipo: {equipo}\nDetalle: {detalle[:1500]}\n\n"
                 "— Clipeo (un solo aviso por episodio; se repite si sigue así en "
                 f"{_opcion('AI_ALERTA_SESION_HORAS', '6')} h)")
        enviado = _invocar("Clipeo: Claude Code sin sesion - el pipeline no puede procesar", texto, cliente)
        if enviado:
            ruta_marca().parent.mkdir(parents=True, exist_ok=True)
            ruta_marca().write_text(json.dumps({"avisado": ahora}), encoding="utf-8")
        return enviado
    except Exception:   # noqa: BLE001 — perfil de AWS ausente, red, boto3 faltante: el error del paso ya lo explica
        return False


def sesion_ok() -> None:
    """Una llamada funcionó: cierra el episodio para que el próximo vencimiento vuelva a avisar."""
    try:
        ruta_marca().unlink(missing_ok=True)
    except OSError:
        pass
