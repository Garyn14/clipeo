"""
puerta.py — CLIP-172: control único delante de todo el panel.

Va como middleware y no ruta por ruta: lo que se agregue mañana nace protegido. Solo pasan sin sesión `/health` y lo
necesario para entrar.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import time
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from app.services import acceso

COOKIE = "clipeo_sesion"
PUBLICAS = {"/health", "/acceso/estado", "/acceso/entrar"}
_REENVIO = ("x-forwarded-for", "x-forwarded-host", "forwarded", "via", "x-real-ip")
_LOCALES = {"localhost", "127.0.0.1", "::1"}
_log = logging.getLogger(__name__)
ultimo_uso = 0.0   # CLIP-177: segundos monótonos de la última vez que alguien usó el panel; lo mira directos/turno.py


def origenes() -> list[str]:
    """Direcciones desde las que se abre el panel."""
    return sorted({"http://localhost:5173", os.environ.get("FRONTEND_URL", "http://localhost:5173").rstrip("/")})


def _nombre(host: str) -> str:
    try:
        return (urlsplit(f"//{host}").hostname or "").lower()
    except ValueError:
        return ""


def es_local(scope) -> bool:
    """¿Pide esta misma computadora, directo? Con un intermediario delante (CloudFront, un proxy) nunca lo es."""
    h = Headers(scope=scope)
    if any(c in h for c in _REENVIO) or _nombre(h.get("host", "")) not in _LOCALES:
        return False
    try:
        return ipaddress.ip_address((scope.get("client") or ("",))[0]).is_loopback
    except ValueError:
        return False


def ficha_de(h: Headers) -> str | None:
    try:
        galleta = SimpleCookie(h.get("cookie", "")).get(COOKIE)
    except CookieError:
        return None
    return galleta.value if galleta else None


def _origen_ajeno(scope, h: Headers) -> bool:
    """Un cambio pedido por otra página web. Los programas (sin cabecera Origin) no entran aquí."""
    origen = h.get("origin")
    if scope["method"] in ("GET", "HEAD", "OPTIONS") or origen is None:
        return False
    return origen.rstrip("/") not in origenes() and urlsplit(origen).netloc.lower() != h.get("host", "").lower()


def _revisar(scope) -> tuple[int, str] | None:
    """None si puede pasar; si no, (código, mensaje)."""
    h = Headers(scope=scope)
    if _origen_ajeno(scope, h):
        return 403, "Este cambio lo pidió otra página: no se hizo."
    if scope["path"] in PUBLICAS:
        return None
    if not acceso.configurado():
        if es_local(scope) and not acceso.exigido():
            return None
        return 401, "El panel no tiene contraseña todavía: elígela en la máquina con `python -m herramientas.acceso`."
    if not acceso.usuario_de(ficha_de(h)):
        return 401, "Entra con tu usuario y contraseña."
    if "x-clipeo-quieto" not in h:   # la pantalla la manda cuando nadie la toca: una pestaña olvidada no cuenta
        global ultimo_uso
        ultimo_uso = time.monotonic()
    return None


class Puerta:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":   # el panel no usa: cerrado hasta que haga falta
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] == "http":
            try:
                rechazo = await run_in_threadpool(_revisar, scope)
            except (OSError, ValueError):   # ante la duda, cerrado
                _log.exception("No se pudo leer el acceso del panel")
                rechazo = (503, "No se pudo comprobar el acceso. Vuelve a elegir la contraseña con `python -m herramientas.acceso`.")
            if rechazo:
                await JSONResponse({"detail": rechazo[1]}, status_code=rechazo[0], headers={"Cache-Control": "no-store"})(scope, receive, send)
                return
        await self.app(scope, receive, send)


class Prefijo:
    """
    CLIP-173: `/api/x` es lo mismo que `/x`.

    En la nube la pantalla y el servidor comparten dirección, y varias rutas se llaman igual (`/publicaciones`,
    `/directos`…): lo que empieza con /api va al servidor y el resto es la pantalla.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/"):
            crudo = scope.get("raw_path") or b""
            scope = {**scope, "path": scope["path"][4:], "raw_path": crudo[4:] if crudo.startswith(b"/api/") else crudo}
        await self.app(scope, receive, send)
