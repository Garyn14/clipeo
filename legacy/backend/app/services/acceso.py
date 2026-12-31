"""
acceso.py — CLIP-172: usuario y contraseña del panel.

Una sola persona usa Clipeo: hay un usuario. La contraseña se elige con `python -m herramientas.acceso` (nunca desde la
web) y aquí solo queda su huella (scrypt), en un archivo fuera de git. Las sesiones se guardan por su huella: quien lea
el archivo no puede entrar con ella.

Sin contraseña elegida, el panel funciona como siempre pero SOLO desde la propia computadora. En un servidor se pone
PANEL_EXIGIR_ACCESO=1 y entonces, sin contraseña, no entra nadie.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

from app.paths import PROJECT_ROOT
from core.config_local import ruta

ARCHIVO: Path = ruta("CLIPEO_ACCESO", PROJECT_ROOT.parent / "data" / "acceso.json")
DIAS_SESION = 30
CLAVE_MIN = 12
_FALLOS_MAX, _VENTANA_S = 5, 60     # 5 fallos por minuto en total: cada intento extra espera
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}

_candado = threading.RLock()
_fallos: list[float] = []
_cache: tuple[tuple[int, int], dict] | None = None


class DemasiadosIntentos(Exception):
    def __init__(self, espera_s: int):
        super().__init__(f"Demasiados intentos. Espera {espera_s} s y vuelve a probar.")
        self.espera_s = espera_s


def _leer() -> dict:
    """El archivo, releído solo si cambió. Un archivo dañado NO equivale a "sin contraseña": lanza ValueError."""
    global _cache
    try:
        st = ARCHIVO.stat()
    except FileNotFoundError:
        return {}
    marca = (st.st_mtime_ns, st.st_size)
    with _candado:
        if _cache is None or _cache[0] != marca:
            dato = json.loads(ARCHIVO.read_text(encoding="utf-8"))
            if not (isinstance(dato, dict) and dato.get("usuario") and dato.get("sal") and dato.get("huella")):
                raise ValueError(f"{ARCHIVO.name} está incompleto")
            _cache = (marca, dato)
        return _cache[1]


def _guardar(dato: dict) -> None:
    global _cache
    ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    tmp = ARCHIVO.with_name(ARCHIVO.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # en Linux, solo lo lee su dueño
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dato, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ARCHIVO)
    _cache = None


def _huella_clave(clave: str, sal: str) -> str:
    return hashlib.scrypt(clave.encode("utf-8"), salt=bytes.fromhex(sal), **_SCRYPT).hex()


def _huella_sesion(ficha: str) -> str:
    return hashlib.sha256(ficha.encode("utf-8")).hexdigest()


def configurado() -> bool:
    return bool(_leer())


def exigido() -> bool:
    """¿El servidor obliga a tener contraseña? (PANEL_EXIGIR_ACCESO=1, en la nube)"""
    return os.environ.get("PANEL_EXIGIR_ACCESO", "").strip().lower() in ("1", "true", "si", "sí")


def fijar(usuario: str, clave: str) -> None:
    """Crea o cambia el acceso. Cierra todas las sesiones abiertas."""
    usuario = usuario.strip()
    if not usuario:
        raise ValueError("Falta el usuario.")
    if len(clave) < CLAVE_MIN:
        raise ValueError(f"La contraseña necesita al menos {CLAVE_MIN} caracteres.")
    if clave.lower() == usuario.lower() or len(set(clave)) < 5:
        raise ValueError("Esa contraseña es muy fácil de adivinar.")
    sal = secrets.token_hex(16)
    with _candado:
        _guardar({"usuario": usuario, "sal": sal, "huella": _huella_clave(clave, sal), "sesiones": {}})


def entrar(usuario: str, clave: str) -> str | None:
    """La ficha de una sesión nueva, o None si no coincide. DemasiadosIntentos si hubo muchos fallos seguidos."""
    with _candado:   # de a uno: varios intentos a la vez no se saltan el límite
        ahora = time.time()
        _fallos[:] = [t for t in _fallos if ahora - t < _VENTANA_S]
        if len(_fallos) >= _FALLOS_MAX:
            raise DemasiadosIntentos(int(_VENTANA_S - (ahora - _fallos[0])) + 1)
        dato = _leer()
        if not dato:
            return None
        clave_ok = hmac.compare_digest(_huella_clave(clave, dato["sal"]), dato["huella"])
        usuario_ok = hmac.compare_digest(usuario.strip().lower().encode("utf-8"), dato["usuario"].lower().encode("utf-8"))
        if not (clave_ok and usuario_ok):
            _fallos.append(ahora)
            return None
        _fallos.clear()
        ficha = secrets.token_urlsafe(32)
        vivas = {h: v for h, v in (dato.get("sesiones") or {}).items() if v > ahora}
        vivas[_huella_sesion(ficha)] = int(ahora + DIAS_SESION * 86400)
        _guardar({**dato, "sesiones": vivas})
        return ficha


def usuario_de(ficha: str | None) -> str | None:
    """El usuario si la sesión existe y no venció."""
    if not ficha:
        return None
    dato = _leer()
    vence = (dato.get("sesiones") or {}).get(_huella_sesion(ficha))
    return dato["usuario"] if vence and vence > time.time() else None


def salir(ficha: str | None) -> None:
    with _candado:
        dato = _leer()
        h = _huella_sesion(ficha or "")
        if h in (dato.get("sesiones") or {}):
            _guardar({**dato, "sesiones": {k: v for k, v in dato["sesiones"].items() if k != h}})
