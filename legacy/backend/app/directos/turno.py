"""
turno.py — CLIP-177: la máquina de AWS trabaja sola de madrugada y se apaga al terminar.

- **De madrugada** (TURNO_HORAS, 1:30 a 4:00; la enciende un horario de AWS) manda al pipeline los directos que trajo nube_maquina:
  de cada cliente, los TURNO_DIRECTOS más antiguos (CLIP-178). Los de menos de TURNO_CORTO_MIN minutos no gastan cupo. Lo demás espera
  a la noche siguiente. Al terminar se apaga, sin esperar una hora fija.
- **Kick** (CLIP-181, kick_noche.py): sus directos grabados van primero y gastan el mismo cupo.
- **Antes de apagarse** (CLIP-180) revisa las tendencias del día y deja programado en AWS todo lo aprobado. Si AWS no responde, espera
  hasta PROGRAMAR_S y se apaga igual: lo que falte se programa al volver a encenderla.
- **Lo que falló o quedó a medias** se retoma una vez. Si vuelve a fallar, avisa por correo.
- **A cualquier hora** se apaga tras TURNO_REPOSO_MIN minutos sin nada en proceso y sin nadie usando el panel, o con el botón Apagar
  (routers/maquina.py). No tiene permiso para apagar: deja el archivo TURNO_APAGAR y systemd hace el resto (infra/servidor/instalar.sh), con la copia de respaldo antes.

Solo corre donde nube_maquina está activa: en la PC no hace nada. Si esto falla, a las 4 a. m. la apaga AWS.
"""

from __future__ import annotations

import os
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from app import puerta
from app.directos import kick_noche, nube, vigilante
from app.paths import STREAM_DATA
from app.publicacion import motor
from app.services import recortes, revision_cola
from captura import directos

ARCHIVO = "_turno.json"
CADA_S = 30
CIERRE_S = 180                     # margen tras el último trabajo de la noche, por si queda algo entre un paso y otro
PROGRAMAR_S = 20 * 60
RECIENTE = timedelta(days=3)      # lo más viejo ya lo vio el operador
_detener = threading.Event()
_hilo: threading.Thread | None = None
_ultimo_trabajo = 0.0
_programando_desde: float | None = None


def _numero(clave: str, defecto: float) -> float:
    return float(os.environ.get(clave) or defecto)


def en_turno(ahora: datetime) -> bool:
    desde, hasta = (os.environ.get("TURNO_HORAS") or "01:30-04:00").split("-")
    return desde <= ahora.strftime("%H:%M") < hasta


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
    """Pide los directos de esta noche. Devuelve cuántos trozos agregó."""
    capturas, dato, noche = _capturas(), _leer(), ahora.date().isoformat()
    tope, corto, n = _numero("TURNO_DIRECTOS", 4), _numero("TURNO_CORTO_MIN", 10) * 60, 0
    cuentan = {c["carpeta"] for c in capturas if sum(_dura(t) for t in c.get("trozos") or []) >= corto}
    if dato.get("noche") != noche or "directos" not in dato:
        dato.update(noche=noche, directos={}, avisado=False)
        dato.pop("segundos", None)
        dato.pop("kick", None)
        for cap in capturas:      # lo que quedó pedido y sin empezar gasta el cupo de hoy
            if cap["carpeta"] in cuentan and _sin_empezar(cap)[0]:
                dato["directos"].setdefault(cap["nicho"], []).append(cap["carpeta"])
        _guardar(dato)
    if kick_noche.buscar(dato, capturas, tope, corto):
        _guardar(dato)
    for cap in capturas:
        carpeta, cupo, libres = cap["carpeta"], dato["directos"].setdefault(cap["nicho"], []), _sin_empezar(cap)[1]
        if not libres:
            continue
        if carpeta in cuentan and carpeta not in cupo:
            if len(cupo) >= tope:
                continue
            cupo.append(carpeta)
            _guardar(dato)      # antes de pedir: si se corta aquí, no se pasa del cupo
        nube.pedir_proceso(carpeta, [t["id"] for t in libres])
        n += len(libres)
    return n


def _a_medias(ahora: datetime) -> list[tuple[str, Path | str, str]]:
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
    return salida + kick_noche.a_medias(ahora - RECIENTE)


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


def trabajando(ahora: datetime | None = None) -> bool:
    from app.services import pipeline_runner
    return bool(pipeline_runner.sesiones_activas() or recortes.sesiones() or nube._estado["descargando"] or any(_sin_empezar(c)[0] for c in _capturas())
                or (en_turno(ahora or datetime.now()) and (_leer().get("kick") or {}).get("cola")))


def _noche_terminada(ahora: datetime) -> bool:
    """Ya se miró qué directos hay y no queda ninguno por traer. Con un error se espera el reposo normal, que da tiempo a reintentar."""
    e = nube._estado
    return (en_turno(ahora) and bool(e["consultado"]) and not e["error"] and not e["errores"]
            and all(c.get("estado") == "grabando" for c in e["capturas"]))


def se_puede_apagar() -> bool:
    return bool(os.environ.get("TURNO_APAGAR"))


def apagar() -> None:
    """Pide el apagado: systemd ve el archivo, hace la copia de respaldo y apaga."""
    Path(os.environ["TURNO_APAGAR"]).touch()


def _programando(reloj: float) -> bool:
    """¿Hay que esperar a que AWS reciba lo aprobado? También lo manda. No espera para siempre."""
    global _programando_desde
    if not motor.programar_pendiente():
        _programando_desde = None
        return False
    if _programando_desde is None:
        _programando_desde = reloj
    return reloj - _programando_desde < PROGRAMAR_S


def _avisar(ahora: datetime) -> None:
    """Un correo por noche, solo si algo no salió."""
    dato = _leer()
    problemas = [f"- {s}: no termino de procesarse" for s, _, _ in _a_medias(ahora)]
    problemas += [f"- {c}: no se pudo traer ({e})" for c, e in nube._estado["errores"].items()]
    problemas += (dato.get("kick") or {}).get("avisos") or []
    if nube._estado["error"]:
        problemas.append(f"- No se pudo mirar que directos hay ({nube._estado['error']})")
    if motor.falta_programar():
        problemas.append("- Hay clips aprobados que no se pudieron programar; se intenta de nuevo al encender la maquina")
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
        kick_noche.cerrar()
        retomar(ahora)
        pedir(ahora)
        kick_noche.lanzar(_leer(), _guardar)
    if trabajando(ahora):
        _ultimo_trabajo = reloj
        vigilante.procesar_en_segundo_plano()
        return "trabajando"
    if en_turno(ahora) and revision_cola.falta():      # como mucho 3 intentos por cliente: no la deja encendida sin fin
        revision_cola.pendientes_en_fondo()
        _ultimo_trabajo = reloj
        return "trabajando"
    if revision_cola._en_curso or _programando(reloj):
        _ultimo_trabajo = reloj
        return "trabajando"
    reposo = _numero("TURNO_REPOSO_MIN", 20) * 60
    if puerta.ultimo_uso and reloj - puerta.ultimo_uso < reposo:
        return "en espera"
    if reloj - _ultimo_trabajo < (CIERRE_S if _noche_terminada(ahora) else reposo) or not se_puede_apagar():
        return "en espera"
    if en_turno(ahora):
        try:
            _avisar(ahora)
        except Exception as e:  # noqa: BLE001 — sin correo igual hay que apagar
            print(f"[TURNO] no se pudo avisar: {type(e).__name__}", flush=True)
    print("[TURNO] sin trabajo y sin nadie en el panel: se apaga", flush=True)
    apagar()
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
