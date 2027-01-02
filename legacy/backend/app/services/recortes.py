"""
recortes.py — CLIP-183: los re-cortes que están en marcha tras editar un clip en la revisión.

Cortar tarda de uno a varios minutos y la página de la nube solo espera 60 s: la edición responde enseguida y el corte sigue en
un hilo. Cada sesión anota los suyos en recortes.json ({clip_id: {estado, titulo, error}}); al terminar bien se borra su nota.
Si Clipeo se reinicia a mitad de un corte, la nota queda y se muestra como interrumpida: el clip sigue como estaba.
"""

from __future__ import annotations

import json
import threading
import traceback
from pathlib import Path
from typing import Callable

ARCHIVO = "recortes.json"
INTERRUMPIDO = "El re-corte se interrumpió porque Clipeo se apagó o se reinició. El clip quedó como estaba: vuelve a editarlo."

# Todo lo que lee y vuelve a guardar los datos de una sesión pasa por aquí, para que dos cambios no se pisen. Nunca se tiene
# tomado mientras se corta.
candado = threading.RLock()
_en_marcha: set[tuple[str, str]] = set()
_lambda, _aqui = threading.Semaphore(4), threading.Semaphore(1)   # cortar aquí ocupa toda la máquina


class RecorteEnMarchaError(Exception):
    def __init__(self) -> None:
        super().__init__("Este clip se está re-cortando. Espera a que termine.")


def _leer(session_dir: Path) -> dict:
    try:
        return json.loads((session_dir / ARCHIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _anotar(session_dir: Path, clip_id: str, nota: dict | None) -> None:
    with candado:
        notas = _leer(session_dir)
        notas.pop(clip_id, None)
        if nota:
            notas[clip_id] = nota
        if notas:
            (session_dir / ARCHIVO).write_text(json.dumps(notas, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            (session_dir / ARCHIVO).unlink(missing_ok=True)


def sesiones() -> set[str]:
    with candado:
        return {s for s, _ in _en_marcha}


def estado(session_dir: Path, clip_id: str) -> dict | None:
    """None = nada que contar. {"estado": "cortando", "titulo"} o {"estado": "error", "error"}."""
    nota = _leer(session_dir).get(clip_id)
    if nota and nota["estado"] == "cortando" and (session_dir.name, clip_id) not in _en_marcha:
        return {"estado": "error", "error": INTERRUMPIDO}
    return nota


def exigir_libre(session_id: str, clip_id: str) -> None:
    with candado:
        if (session_id, clip_id) in _en_marcha:
            raise RecorteEnMarchaError()


def olvidar(session_dir: Path, clip_id: str) -> None:
    """El operador ya decidió qué hacer con el clip: el aviso de un corte fallido sobra."""
    if clip_id in _leer(session_dir):
        _anotar(session_dir, clip_id, None)


def lanzar(session_dir: Path, clip_id: str, titulo: list[str], cortar: Callable[[], None]) -> threading.Thread:
    """Corre `cortar` en un hilo. El que llama ya tiene el candado y comprobó que el clip está libre."""
    from edicion_video import corte_remoto
    clave = (session_dir.name, clip_id)
    _anotar(session_dir, clip_id, {"estado": "cortando", "titulo": titulo})
    _en_marcha.add(clave)

    def correr() -> None:
        nota = None
        try:
            with _lambda if corte_remoto.activo() else _aqui:
                cortar()
        except Exception as e:  # noqa: BLE001 — el motivo se muestra en la tarjeta del clip
            traceback.print_exc()
            nota = {"estado": "error", "error": f"No se pudo re-cortar: {e}"}
        with candado:      # las dos cosas juntas: la pantalla nunca ve un corte terminado como interrumpido
            try:
                _anotar(session_dir, clip_id, nota)
            finally:
                _en_marcha.discard(clave)

    hilo = threading.Thread(target=correr, name=f"recorte-{clip_id}", daemon=True)
    try:
        hilo.start()
    except RuntimeError:
        _en_marcha.discard(clave)
        raise
    return hilo
