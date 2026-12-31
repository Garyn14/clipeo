"""
turno.py — CLIP-177: la máquina de AWS trabaja sola de madrugada y se apaga al terminar.

- **De madrugada** (TURNO_HORAS, 3 a 8 a. m.; la enciende un horario de AWS) manda al pipeline los trozos que trajo nube_maquina,
  del más antiguo al más nuevo, hasta TURNO_TOPE_H horas de video por noche. Lo demás espera a la noche siguiente.
- **Lo que falló o quedó a medias** se retoma una vez. Si vuelve a fallar, avisa por correo.
- **A cualquier hora** se apaga tras TURNO_REPOSO_MIN minutos sin nada en proceso y sin nadie usando el panel. No tiene permiso
  para apagar: deja el archivo TURNO_APAGAR y systemd hace el resto (infra/servidor/instalar.sh), con la copia de respaldo antes.

Solo corre donde nube_maquina está activa: en la PC no hace nada. Si esto falla, a las 8 a. m. la apaga AWS.
"""

from __future__ import annotations

import os
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from app import puerta
from app.directos import nube, vigilante
from app.paths import STREAM_DATA
from captura import directos

ARCHIVO = "_turno.json"
CADA_S = 30
RECIENTE = timedelta(days=3)      # lo más viejo ya lo vio el operador
_detener = threading.Event()
_hilo: threading.Thread | None = None
_ultimo_trabajo = 0.0


def _numero(clave: str, defecto: float) -> float:
    return float(os.environ.get(clave) or defecto)


def en_turno(ahora: datetime) -> bool:
    desde, hasta = (int(h) for h in (os.environ.get("TURNO_HORAS") or "3-8").split("-"))
    return desde <= ahora.hour < hasta


def _capturas() -> list[dict]:
    propias = [c for c in directos.capturas(STREAM_DATA) if c.get("origen") == "nube" and c.get("nicho")]
    return sorted(propias, key=lambda c: c.get("inicio") or "")


def _dura(trozo: dict) -> float:
    return (datetime.fromisoformat(trozo["fin"]) - datetime.fromisoformat(trozo["inicio"])).total_seconds()


def _sin_empezar(cap: dict) -> tuple[list[dict], list[dict]]:
    """(ya pedidos que esperan su lugar, sin pedir) de una captura."""
    pedidos, marcas = nube.trozos_pedidos(cap["carpeta"]), vigilante.procesados(cap["carpeta"])
    libres = [t for t in cap.get("trozos") or [] if t["id"] not in marcas and t.get("estado") in ("listo", "parcial")]
    esperan = [t for t in libres if pedidos is None or t["id"] in pedidos]
    return esperan, [t for t in libres if t not in esperan and (t.get("bytes") or 0) >= vigilante.BYTES_MINIMOS]


def _leer() -> dict:
    return directos.leer_json(STREAM_DATA / ARCHIVO) or {}


def _guardar(dato: dict) -> None:
    directos.escribir_json(STREAM_DATA / ARCHIVO, dato)


def pedir(ahora: datetime) -> int:
    """Pide los trozos de esta noche. Devuelve cuántos agregó."""
    capturas, dato, noche = _capturas(), _leer(), ahora.date().isoformat()
    if dato.get("noche") != noche:      # lo que quedó pedido y sin empezar gasta el cupo de hoy
        dato.update(noche=noche, segundos=sum(_dura(t) for c in capturas for t in _sin_empezar(c)[0]), avisado=False)
    tope, n = _numero("TURNO_TOPE_H", 2) * 3600, 0
    for cap in capturas:
        for t in _sin_empezar(cap)[1]:
            if dato["segundos"] and dato["segundos"] + _dura(t) > tope:
                _guardar(dato)
                return n
            dato["segundos"] += _dura(t)
            _guardar(dato)
            nube.pedir_proceso(cap["carpeta"], [t["id"]])
            n += 1
    _guardar(dato)
    return n


def _a_medias(ahora: datetime) -> list[tuple[str, Path, str]]:
    """(sesión, video, cliente) de lo que se lanzó hace poco, no está corriendo y no terminó."""
    from app.services import pipeline_runner
    activas, salida = pipeline_runner.sesiones_activas(), []
    for cap in _capturas():
        for trozo in cap.get("trozos") or []:
            marca = vigilante.procesados(cap["carpeta"]).get(trozo["id"]) or {}
            sesion = marca.get("sesion")
            if not sesion or sesion in activas or ahora - datetime.fromisoformat(marca["ts"]) > RECIENTE:
                continue
            if not (STREAM_DATA / sesion).is_dir():      # la borró el operador
                continue
            chunks = ((directos.leer_json(STREAM_DATA / sesion / "pipeline_estado.json") or {}).get("chunks") or {}).values()
            if not chunks or any(c.get("estado") != "completado" for c in chunks):
                salida.append((sesion, STREAM_DATA / cap["carpeta"] / trozo["archivo"], cap["nicho"]))
    return salida


def _en_error(sesion: str) -> tuple[str | None, list[str] | None]:
    """El paso que falló: el pipeline no lo repite si no se le pide. (None, None) si solo quedó a medias."""
    estado = directos.leer_json(STREAM_DATA / sesion / "pipeline_estado.json") or {}
    for chunk_id, pasos in [(None, estado.get("pasos") or {}), *((k, c.get("pasos") or {}) for k, c in (estado.get("chunks") or {}).items())]:
        for paso, dato in pasos.items():
            if dato.get("estado") == "error":
                return paso, [chunk_id] if chunk_id else None
    return None, None


def retomar(ahora: datetime) -> str | None:
    """Relanza una sesión a medias, de a una y una sola vez cada una."""
    from app.services import pipeline_runner
    if pipeline_runner.sesiones_activas():
        return None
    dato = _leer()
    for sesion, video, nicho in _a_medias(ahora):
        if sesion in dato.get("retomadas", []):
            continue
        dato["retomadas"] = [*dato.get("retomadas", []), sesion][-200:]
        _guardar(dato)      # antes de lanzar: pase lo que pase, no se repite sin fin
        try:
            paso, chunks = _en_error(sesion)
            pipeline_runner.relaunch(sesion, reintentar=paso, chunks=chunks)
        except FileNotFoundError:      # se cortó antes de anotar nada
            pipeline_runner.launch_trozo(video, sesion, nicho)
        return sesion
    return None


def trabajando() -> bool:
    from app.services import pipeline_runner
    return bool(pipeline_runner.sesiones_activas() or nube._estado["descargando"] or any(_sin_empezar(c)[0] for c in _capturas()))


def _avisar(ahora: datetime) -> None:
    """Un correo por noche, solo si algo no salió."""
    dato = _leer()
    problemas = [f"- {s}: no termino de procesarse" for s, _, _ in _a_medias(ahora)]
    problemas += [f"- {c}: no se pudo traer ({e})" for c, e in nube._estado["errores"].items()]
    if nube._estado["error"]:
        problemas.append(f"- No se pudo mirar que directos hay ({nube._estado['error']})")
    if not problemas or dato.get("avisado"):
        return
    import boto3
    cuenta = boto3.client("sts", region_name="us-east-2").get_caller_identity()["Account"]
    boto3.client("sns", region_name="us-east-2").publish(
        TopicArn=f"arn:aws:sns:us-east-2:{cuenta}:clipeo-alertas", Subject="Clipeo: algo no salio esta madrugada en la nube",
        Message="La maquina de la nube termino su turno, pero quedo esto pendiente:\n\n" + "\n".join(problemas)
                + "\n\nEnciende la maquina desde la pagina para revisarlo.")
    _guardar({**dato, "avisado": True})


def tick(ahora: datetime | None = None, reloj: float | None = None) -> str:
    """Una vuelta. `reloj` son segundos monótonos: la hora de la máquina se ajusta sola al encender."""
    global _ultimo_trabajo
    ahora, reloj = ahora or datetime.now(), time.monotonic() if reloj is None else reloj
    if en_turno(ahora):
        retomar(ahora)
        pedir(ahora)
    if trabajando():
        _ultimo_trabajo = reloj
        vigilante.procesar_en_segundo_plano()
        return "trabajando"
    if reloj - max(_ultimo_trabajo, puerta.ultimo_uso) < _numero("TURNO_REPOSO_MIN", 20) * 60:
        return "en espera"
    apagar = os.environ.get("TURNO_APAGAR")
    if not apagar:
        return "en espera"
    if en_turno(ahora):
        try:
            _avisar(ahora)
        except Exception as e:  # noqa: BLE001 — sin correo igual hay que apagar
            print(f"[TURNO] no se pudo avisar: {type(e).__name__}", flush=True)
    print("[TURNO] sin trabajo y sin nadie en el panel: se apaga", flush=True)
    Path(apagar).touch()
    return "apagando"


def _bucle() -> None:
    while not _detener.wait(CADA_S):
        try:
            if tick() == "apagando":
                return
        except Exception:  # noqa: BLE001 — se reintenta en la vuelta siguiente
            traceback.print_exc()


def iniciar() -> None:
    global _hilo, _ultimo_trabajo
    if not nube.nube_maquina.activa() or (_hilo and _hilo.is_alive()):
        return
    _ultimo_trabajo = time.monotonic()      # recién encendida (o recién reiniciada) espera el reposo completo
    _detener.clear()
    _hilo = threading.Thread(target=_bucle, name="turno-nube", daemon=True)
    _hilo.start()


def detener() -> None:
    _detener.set()
