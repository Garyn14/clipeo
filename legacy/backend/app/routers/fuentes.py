"""
fuentes.py — CLIP-63: página "Fuentes" del panel (fuentes estáticas por nicho, S14). Todo manual: sin cron.

GET  /fuentes                    nichos con fuentes.yaml
GET  /fuentes/{nicho}            canales, candidatos, historial reciente, última revisión y estado de Colab
POST /fuentes/{nicho}/ejecutar   {dias? | ultimos?} → revisa los canales y registra lo nuevo
POST /fuentes/{nicho}/procesar   {ids} → corre el pipeline en segundo plano (log en runs_logs/)
POST /fuentes/{nicho}/descartar  {ids} → el operador descarta videos por procesar (CLIP-71)

CLIP-71: `candidatos` es el resultado de la última búsqueda (+ links a mano); `anteriores`, lo pendiente de búsquedas
previas o de canales quitados (el panel lo muestra plegado).

CLIP-66/67 (administrar fuentes):
GET    /fuentes/tipos                          tipos de fuente (implementados y "próximamente")
POST   /fuentes/{nicho}/canales/previsualizar  {plataforma, entrada} → canal + últimos 5 videos (no guarda)
POST   /fuentes/{nicho}/canales                {plataforma, entrada, rol, nombre?}
PATCH  /fuentes/{nicho}/canales                {url, activo?, rol?, nombre?}
DELETE /fuentes/{nicho}/canales?url=…          (el historial se conserva)
PUT    /fuentes/{nicho}/palabras               {palabras}
POST   /fuentes/{nicho}/manual                 {links, rol} → candidatos
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.paths import PROJECT_ROOT  # noqa: F401 — parcha sys.path
from app.services import subidas
from investigacion import comun, fuentes_config as fc, fuentes_estaticas as fe, tipos_fuente as tf

router = APIRouter(prefix="/fuentes", tags=["fuentes"])
LOGS = PROJECT_ROOT / "backend" / "runs_logs"


class EjecutarBody(BaseModel):
    dias: int | None = None
    ultimos: int | None = None


class ProcesarBody(BaseModel):
    ids: list[str]


class CanalBody(BaseModel):
    plataforma: str = "youtube"
    entrada: str
    rol: str = ""                      # obligatorio al agregar (la vista previa no lo necesita)
    nombre: str | None = None


class EditarCanalBody(BaseModel):
    url: str
    activo: bool | None = None
    rol: str | None = None
    nombre: str | None = None


class PalabrasBody(BaseModel):
    palabras: list[str]


class ManualBody(BaseModel):
    links: list[str]
    rol: str                           # obligatorio: propio o medios


class VideoSubidoBody(BaseModel):
    titulo: str
    rol: str
    nombre: str
    bytes: int
    link: str = ""
    canal: str = ""
    fecha: str = ""


class SubidaBody(BaseModel):
    nombre: str
    bytes: int


class TerminarBody(BaseModel):
    aunque_difiera: bool = False


def _error_fuente(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


def _existe(nicho: str) -> None:
    if not (comun.carpeta_nicho(nicho) / "fuentes.yaml").exists():
        raise HTTPException(404, f"El nicho {nicho} no tiene fuentes.yaml")


def _cliente(nicho: str, config: dict) -> str:
    return config.get("cliente") or (config.get("sobre") or nicho).replace("_", " ").title()


def _con_plataforma(filas: list[dict]) -> list[dict]:
    """CLIP-72: cada video con su plataforma (YouTube, Kick, o el dominio del sitio), deducida del link."""
    # CLIP-107: duración legible ("1h 10m") cuando la fuente la dio; si no, None y el panel no muestra nada
    return [{**f, "plataforma": tf.plataforma_de(f.get("url")), "duracion": tf.duracion_texto(f.get("duracion_s")),
             "hay_que_subir": f.get("estado") in ("nuevo", "error") and subidas.hay_que_subir(f)}
            for f in filas]


@router.get("")
def nichos():
    """Clientes con fuentes: para el selector (nombre visible, canales y candidatos pendientes)."""
    base = comun.RAIZ / "investigacion"
    salida = []
    for nicho in sorted(p.parent.name for p in base.glob("*/fuentes.yaml")):
        config = fe.cargar_config(nicho)
        salida.append({"nicho": nicho, "cliente": _cliente(nicho, config),
                       "canales": len(config.get("canales") or []), "candidatos": len(fe.candidatos(nicho))})
    return salida


@router.get("/tipos")
def tipos():
    return tf.tipos()


@router.get("/{nicho}")
def detalle(nicho: str):
    _existe(nicho)
    config = fe.cargar_config(nicho)
    try:
        estado = json.loads((comun.carpeta_nicho(nicho) / "fuentes_estado.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        estado = {}
    aportes = fc.aportes(nicho)
    try:
        sugerencias = fe.descubrir(nicho)[:10]
    except Exception:  # noqa: BLE001 — sin búsqueda de medios previa no hay sugerencias
        sugerencias = []
    actual = fe.estado_actual(fe.leer_historial(nicho))
    cands, previos = fe._pendientes(nicho)
    historial = sorted(actual.values(), key=lambda f: f.get("detectado") or "", reverse=True)[:60]
    try:
        # CLIP-130: lo que importa aquí es si se puede transcribir con el motor elegido (Colab o Groq)
        from transcripcion.video_transcriber import estado_transcripcion
        transcripcion = estado_transcripcion(timeout=5)
    except Exception as e:   # noqa: BLE001
        transcripcion = {"motor": "colab", "vivo": False, "motivo": str(e), "respaldo": None}
    return {
        "nicho": nicho,
        "cliente": _cliente(nicho, config),
        "activo": config.get("activo", True),
        "ventana_inicial_dias": config.get("ventana_inicial_dias", 7),
        "canales": [{**c, "plataforma": c.get("plataforma", "youtube"), "ultima_revision": estado.get(c.get("url")),
                     "aportes": aportes.get(c.get("nombre"), {})} for c in config.get("canales") or []],
        "palabras_clave": config.get("palabras_clave") or [],
        "sugerencias": sugerencias,
        "candidatos": _con_plataforma(sorted(cands, key=lambda f: f.get("publicado") or "", reverse=True)),
        "anteriores": _con_plataforma(sorted(previos, key=lambda f: f.get("publicado") or "", reverse=True)),
        "ultima_busqueda": {k: v for k, v in fe.ultima_busqueda(nicho).items() if k != "ids"} or None,
        "historial": _con_plataforma(historial),
        "colab": transcripcion,   # nombre histórico: hoy es el motor de transcripción elegido (CLIP-130)
    }


@router.post("/{nicho}/ejecutar")
def ejecutar(nicho: str, body: EjecutarBody):
    _existe(nicho)
    return fe.ejecutar(nicho, dias=body.dias, ultimos=body.ultimos)


@router.post("/{nicho}/procesar")
def procesar(nicho: str, body: ProcesarBody):
    _existe(nicho)
    # Por procesar (de la última búsqueda o anteriores) o con error (reintento)
    validos = {i: f for i, f in fe.estado_actual(fe.leer_historial(nicho)).items() if f.get("estado") in ("nuevo", "error")}
    ids = [i for i in body.ids if i in validos]
    if not ids:
        raise HTTPException(400, "Ningún candidato válido para procesar")
    sin_archivo = [i for i in ids if subidas.hay_que_subir(validos[i])]
    if sin_archivo:
        raise HTTPException(400, f"Falta subir el archivo de {len(sin_archivo)} video(s): desde la nube no se pueden descargar.")
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"fuentes_{nicho}_{datetime.now():%Y%m%d_%H%M%S}.log"
    with log.open("w", encoding="utf-8") as salida:
        proc = subprocess.Popen([sys.executable, "-u", "-m", "investigacion.fuentes_estaticas", "procesar", nicho, *ids],
                                cwd=str(PROJECT_ROOT), stdout=salida, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    # Si se cae al arrancar, avisarlo en vez de decir "procesando" (2026-11-19: falló por la codificación)
    for _ in range(6):
        time.sleep(0.5)
        if proc.poll() is not None:
            break
    if proc.poll() not in (None, 0):
        cola = log.read_text(encoding="utf-8", errors="replace")[-600:]
        raise HTTPException(500, f"El procesamiento falló al arrancar: {cola}")
    return {"iniciado": ids, "log": log.name}


@router.post("/{nicho}/descartar")
def descartar(nicho: str, body: ProcesarBody):
    _existe(nicho)
    descartados = fe.descartar(nicho, body.ids)
    if not descartados:
        raise HTTPException(400, "Ningún video por procesar para descartar")
    for vid in descartados:
        subidas.olvidar(nicho, vid)
    return {"descartados": descartados}


# ── CLIP-180: subir el archivo de un video ─────────────────

@router.post("/{nicho}/videos")
def registrar_video(nicho: str, body: VideoSubidoBody):
    _existe(nicho)
    try:
        return {"id": subidas.registrar(nicho, body.titulo, body.rol, body.nombre, body.bytes, body.link, body.canal, body.fecha)}
    except subidas.SubidaError as e:
        raise _error_fuente(e)


@router.post("/{nicho}/subidas/{vid}")
def empezar_subida(nicho: str, vid: str, body: SubidaBody):
    _existe(nicho)
    try:
        return {"recibido": subidas.empezar(nicho, vid, body.nombre, body.bytes)}
    except subidas.SubidaError as e:
        raise _error_fuente(e)


@router.put("/{nicho}/subidas/{vid}")
async def recibir_parte(nicho: str, vid: str, desde: int, request: Request):
    parte = bytearray()
    async for pedazo in request.stream():
        parte += pedazo
        if len(parte) > subidas.PARTE_MAX:
            raise HTTPException(413, "Parte demasiado grande")
    try:
        return {"recibido": await run_in_threadpool(subidas.recibir, nicho, vid, desde, bytes(parte))}
    except subidas.SubidaError as e:
        raise _error_fuente(e)


@router.post("/{nicho}/subidas/{vid}/terminar")
def terminar_subida(nicho: str, vid: str, body: TerminarBody):
    """Comprueba el archivo y lo manda a procesar."""
    _existe(nicho)
    try:
        sesion = subidas.terminar(nicho, vid, body.aunque_difiera)
    except subidas.NoCoincide as e:
        raise HTTPException(409, str(e))
    except subidas.SubidaError as e:
        raise _error_fuente(e)
    procesar(nicho, ProcesarBody(ids=[vid]))
    return {"sesion": sesion}


@router.delete("/{nicho}/subidas/{vid}")
def cancelar_subida(nicho: str, vid: str):
    _existe(nicho)
    subidas.cancelar(nicho, vid)
    return {"ok": True}


# ── CLIP-66/67: administrar fuentes ─────────────────────────

@router.post("/{nicho}/canales/previsualizar")
def previsualizar(nicho: str, body: CanalBody):
    _existe(nicho)
    try:
        return fc.previsualizar(body.plataforma, body.entrada)
    except tf.FuenteError as e:
        raise _error_fuente(e)


@router.post("/{nicho}/canales")
def agregar_canal(nicho: str, body: CanalBody):
    _existe(nicho)
    try:
        return fc.agregar_canal(nicho, body.plataforma, body.entrada, body.rol, body.nombre)
    except tf.FuenteError as e:
        raise _error_fuente(e)


@router.patch("/{nicho}/canales")
def editar_canal(nicho: str, body: EditarCanalBody):
    _existe(nicho)
    try:
        return fc.editar_canal(nicho, body.url, activo=body.activo, rol=body.rol, nombre=body.nombre)
    except tf.FuenteError as e:
        raise _error_fuente(e)


@router.delete("/{nicho}/canales")
def quitar_canal(nicho: str, url: str):
    _existe(nicho)
    try:
        fc.quitar_canal(nicho, url)
    except tf.FuenteError as e:
        raise _error_fuente(e)
    return {"ok": True}


@router.put("/{nicho}/palabras")
def palabras(nicho: str, body: PalabrasBody):
    _existe(nicho)
    return {"palabras": fc.guardar_palabras(nicho, body.palabras)}


@router.post("/{nicho}/manual")
def manual(nicho: str, body: ManualBody):
    _existe(nicho)
    try:
        return {"resultados": fc.agregar_links(nicho, body.links, body.rol)}
    except tf.FuenteError as e:
        raise _error_fuente(e)
