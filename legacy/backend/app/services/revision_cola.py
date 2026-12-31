"""
revision_cola.py — CLIP-160: una vez al día por cliente, adelanta en la cola los clips cuyo tema no puede esperar.

Cada hora mira si a algún cliente le falta la revisión de hoy; casi siempre no hace nada. Si la IA falla, la cola queda
como estaba y se reintenta a la hora siguiente. REVISION_COLA_MOTOR=0 lo apaga (el botón del panel sigue funcionando).
"""

from __future__ import annotations

import json
import os
import threading
import time
import traceback
from datetime import date, datetime
from datetime import time as hora_del_dia
from pathlib import Path

from app.paths import PROJECT_ROOT, STREAM_DATA
from agentes import juez
from agentes import revision_cola as ia
from app.publicacion import cola, db, horarios, motor
from app.publicacion.db import PLATAFORMAS
from core.config_local import ruta
from investigacion import negocio

ESPERA_INICIAL_S = 180   # deja arrancar al panel
INTERVALO_S = 3600
MAX_FALLOS_DIA = 3

_detener = threading.Event()
_hilo: threading.Thread | None = None
_de_noche: threading.Thread | None = None
_lock = threading.Lock()          # una revisión a la vez
_en_curso: set[str] = set()


def _ruta_estado(nicho: str) -> Path:
    return ruta("CLIPEO_REVISION_COLA", PROJECT_ROOT.parent / "data" / "revision_cola") / f"{nicho}.json"


def estado(nicho: str) -> dict:
    try:
        datos = json.loads(_ruta_estado(nicho).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        datos = {}
    return {**datos, "en_curso": nicho in _en_curso}


def _guardar(nicho: str, datos: dict) -> None:
    destino = _ruta_estado(nicho)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    temporal.replace(destino)


def _resumenes(session_id: str) -> dict[str, str]:
    """clip_id → de qué trata, según el juez."""
    salida = {}
    for archivo in sorted((STREAM_DATA / session_id / "contenido_chunks").glob("*.json")):
        try:
            items = json.loads(archivo.read_text(encoding="utf-8"))["contenido"]
            salida.update({i["clip_id"]: (i.get("juez") or {}).get("en_juego") or "" for i in items if i.get("clip_id")})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return salida


def candidatos(conn, nicho: str) -> list[dict]:
    """Los clips que esperan (una vez cada uno, aunque estén en 3 plataformas) y que el operador no ordenó a mano."""
    vistos: dict[tuple[str, str], dict] = {}
    fijos = set()
    for plataforma in PLATAFORMAS:
        for p in cola.en_fila(conn, nicho, plataforma):
            clave = (p["session_id"], p["clip_id"])
            if cola.es_del_operador(p):
                fijos.add(clave)
            c = vistos.setdefault(clave, {"clave": clave, "titulo": None})
            c["titulo"] = c["titulo"] or p["titulo"]
            if p["prioridad_auto"]:
                c.update(tema=p["prioridad_motivo"], hasta=p["prioridad_hasta"][:10])
    sesiones: dict[str, tuple] = {}
    salida = []
    for clave, c in vistos.items():
        if clave in fijos:
            continue
        if clave[0] not in sesiones:
            sesiones[clave[0]] = (_resumenes(clave[0]), juez.fecha_grabacion(STREAM_DATA / clave[0]))
        resumenes, grabado = sesiones[clave[0]]
        salida.append({**c, "resumen": resumenes.get(clave[1], ""), "grabado": grabado.isoformat() if grabado else None})
    return salida


def _fin_del_dia(d: date) -> str:
    return horarios.iso(datetime.combine(d, hora_del_dia(23, 59), tzinfo=horarios.ZONA))


def revisar(nicho: str) -> dict:
    """Revisa la cola del cliente y la reordena. Devuelve (y guarda) el resultado; un fallo no cambia la cola."""
    with _lock:
        _en_curso.add(nicho)
        momento = horarios.ahora()
        hoy = momento.date()
        previo = {k: v for k, v in estado(nicho).items() if k != "en_curso"}
        datos = {"revisada_en": horarios.iso(momento), "error": None}
        conn = db.conectar()
        try:
            proveedor = os.environ.get("AI_PROVIDER", "claude_cli").strip().lower()
            if proveedor != "claude_cli":   # nunca gastar la API en esto, ni quedarse esperando una respuesta manual
                raise RuntimeError("la revisión de temas solo usa Claude Code (AI_PROVIDER=claude_cli)")
            clips = candidatos(conn, nicho)
            inicio = time.monotonic()
            elegidos, meta = ia.elegir(negocio.nombre_cliente(nicho), clips, hoy) if clips else ({}, {})
            segundos = round(time.monotonic() - inicio, 1)
            temas = {clips[n - 1]["clave"]: (e["tema"], _fin_del_dia(e["hasta"])) for n, e in elegidos.items()}
            cambio = cola.aplicar_temas(conn, nicho, temas)
            titulos = {c["clave"]: c["titulo"] for c in clips}
            datos.update(
                fecha=hoy.isoformat(), clips=len(clips), segundos=segundos, uso=meta.get("usage"),
                nuevos=len(cambio["nuevos"]), devueltos=len(cambio["devueltos"]),
                adelantados=[{"titulo": titulos[k], "tema": t, "hasta": h[:10]} for k, (t, h) in temas.items()])
            if cambio["remoto"]:
                motor.sincronizar_en_fondo()   # una sola vez, con todos los cambios juntos
        except Exception as e:  # noqa: BLE001 — se informa en el panel y se reintenta
            traceback.print_exc()
            fallos = previo.get("fallos", 0) if previo.get("fecha_fallos") == hoy.isoformat() else 0
            datos = {**previo, **datos, "error": f"{type(e).__name__}: {e}"[:300],
                     "fallos": fallos + 1, "fecha_fallos": hoy.isoformat()}
        finally:
            conn.close()
            _guardar(nicho, datos)
            _en_curso.discard(nicho)
        return datos


def revisar_en_fondo(nicho: str) -> bool:
    """El botón del panel. False si ya se está revisando ese cliente."""
    if nicho in _en_curso:
        return False
    _en_curso.add(nicho)
    threading.Thread(target=revisar, args=(nicho,), name=f"revision-cola-{nicho}", daemon=True).start()
    return True


def _toca(nicho: str, hoy: str) -> bool:
    e = estado(nicho)
    if e["en_curso"] or e.get("fecha") == hoy:
        return False
    return not (e.get("fecha_fallos") == hoy and e.get("fallos", 0) >= MAX_FALLOS_DIA)


def _con_cola() -> list[str]:
    conn = db.conectar()
    try:
        return [f["nicho"] for f in conn.execute(
            "SELECT DISTINCT p.nicho FROM publicaciones p JOIN cuentas c ON c.nicho = p.nicho "
            "WHERE p.estado IN ('en_cola', 'encargada') ORDER BY p.nicho")]
    finally:
        conn.close()


def _maquina_ocupada() -> bool:
    """La máquina de la nube solo tiene 2 GB: la revisión no coincide con un video en proceso."""
    if not os.environ.get("TURNO_APAGAR"):
        return False
    from app.services import pipeline_runner
    return bool(pipeline_runner.sesiones_activas())


def revisar_pendientes() -> None:
    if _maquina_ocupada():
        return
    hoy = horarios.ahora().date().isoformat()
    for nicho in _con_cola():
        if _detener.is_set():
            return
        if _toca(nicho, hoy):
            r = revisar(nicho)
            print(f"[REVISION COLA] {nicho}: " + (r["error"] or f"{len(r['adelantados'])} de {r['clips']} clip(s) con tema"))


def falta() -> bool:
    """¿Queda algún cliente por revisar hoy? Lo mira la máquina de la nube antes de apagarse (directos/turno.py)."""
    if os.environ.get("REVISION_COLA_MOTOR", "1") == "0":
        return False
    hoy = horarios.ahora().date().isoformat()
    return bool(_en_curso) or any(_toca(n, hoy) for n in _con_cola())


def pendientes_en_fondo() -> None:
    """Lo pide el turno de madrugada al acabar los videos, sin esperar a la hora siguiente. De a una."""
    global _de_noche
    if _de_noche and _de_noche.is_alive():
        return
    _de_noche = threading.Thread(target=revisar_pendientes, name="revision-cola-noche", daemon=True)
    _de_noche.start()


def _bucle() -> None:
    espera = ESPERA_INICIAL_S
    while not _detener.wait(espera):
        try:
            revisar_pendientes()
        except Exception:  # noqa: BLE001 — un problema puntual no apaga el hilo
            traceback.print_exc()
        espera = INTERVALO_S


def iniciar() -> None:
    global _hilo
    if os.environ.get("REVISION_COLA_MOTOR", "1") == "0" or (_hilo and _hilo.is_alive()):
        return
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, name="revision-cola", daemon=True)
    _hilo.start()


def detener() -> None:
    _detener.set()
