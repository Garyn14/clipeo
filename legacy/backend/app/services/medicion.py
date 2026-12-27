"""
medicion.py — CLIP-157: hilo del panel que mide los clips publicados a los 2 y a los 7 días.

Revisa cada hora y casi siempre no consulta nada (la edad se calcula sin red). MEDICION_MOTOR=0 lo apaga.
"""

from __future__ import annotations

import os
import threading
import traceback

from app.paths import PROJECT_ROOT  # noqa: F401 — parcha sys.path
from investigacion import medicion_auto, negocio

ESPERA_INICIAL_S = 120   # deja arrancar al panel
INTERVALO_S = 3600

_detener = threading.Event()
_hilo: threading.Thread | None = None


def revisar_todos() -> None:
    for nicho in negocio.clientes():
        if _detener.is_set():
            return
        try:
            n = medicion_auto.pasada(nicho, esperar=_detener.wait)
            if n:
                print(f"[MEDICION] {nicho}: {n} clip(s) medido(s)")
        except Exception:  # noqa: BLE001 — un cliente con problemas no frena a los demás
            traceback.print_exc()


def _bucle() -> None:
    espera = ESPERA_INICIAL_S
    while not _detener.wait(espera):
        revisar_todos()
        espera = INTERVALO_S


def iniciar() -> None:
    global _hilo
    if os.environ.get("MEDICION_MOTOR", "1") == "0" or (_hilo and _hilo.is_alive()):
        return
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, name="medicion-publicados", daemon=True)
    _hilo.start()


def detener() -> None:
    _detener.set()
