"""
directos.py — CLIP-88/90 (épica L1, CLIP-86): API de la sección Directos.

Cuentas de directo por cliente (alta, pausa, baja), último chequeo, capturas en curso y recientes, y acciones:
revisar ahora, grabar ahora (sin verificar) y detener una captura.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.directos import lista, nube, vigilante
from app.paths import STREAM_DATA
from app.services import pipeline_runner
from captura import directos, tipos_directo
from investigacion.negocio import nombre_cliente

router = APIRouter(prefix="/directos", tags=["directos"])

CAPTURAS_POR_CLIENTE = 30


def _cliente(nicho: str, chequeos: dict, activas: dict) -> dict:
    cuentas = []
    pausas = directos.pausas(STREAM_DATA)
    for c in directos.leer(nicho)["cuentas"]:
        clave = directos.clave_cuenta(nicho, c["plataforma"], c["usuario"])
        cuentas.append({**c, "chequeo": chequeos.get(clave), "grabando": vigilante.activa(nicho, c),
                        "detenida_desde": pausas.get(clave)})   # CLIP-92
    capturas = directos.capturas(STREAM_DATA, nicho)[:CAPTURAS_POR_CLIENTE]
    for cap in capturas:
        if cap.get("estado") == "grabando" and not vigilante._vivo(cap.get("pid"), cap.get("inicio")):
            cap["estado"], cap["motivo"] = "interrumpido", "el grabador se cerró sin terminar (¿se reinició la PC?)"
    capturas = [lista.completar(cap, activas) for cap in capturas]
    return {"nicho": nicho, "cliente": nombre_cliente(nicho), "cuentas": cuentas, "capturas": capturas}


@router.get("")
def resumen():
    chequeos = directos.chequeos(STREAM_DATA)
    activas = pipeline_runner.sesiones_activas()
    return {
        "plataformas": [t.describir() for t in tipos_directo.REGISTRO.values()],
        "vigilante": vigilante.estado(),
        "nube": nube.estado(),
        "clientes": [_cliente(n, chequeos, activas) for n in directos.clientes()],
    }


class CuentaNueva(BaseModel):
    plataforma: str = "tiktok"
    usuario: str
    trozo_min: int = directos.TROZO_MIN_DEFECTO
    procesar: bool = True


class CambiosCuenta(BaseModel):
    activo: bool | None = None
    procesar: bool | None = None
    trozo_min: int | None = None


def _error(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


@router.post("/{nicho}/cuentas")
def agregar(nicho: str, body: CuentaNueva):
    try:
        return directos.agregar(nicho, body.plataforma, body.usuario, body.trozo_min, body.procesar)
    except tipos_directo.DirectoError as e:
        raise _error(e)


@router.patch("/{nicho}/cuentas/{plataforma}/{usuario}")
def actualizar(nicho: str, plataforma: str, usuario: str, body: CambiosCuenta):
    try:
        return directos.actualizar(nicho, plataforma, usuario, **body.model_dump())
    except tipos_directo.DirectoError as e:
        raise _error(e)


@router.delete("/{nicho}/cuentas/{plataforma}/{usuario}")
def quitar(nicho: str, plataforma: str, usuario: str):
    try:
        directos.quitar(nicho, plataforma, usuario)
    except tipos_directo.DirectoError as e:
        raise _error(e)
    return {"ok": True}


@router.post("/revisar")
def revisar():
    """Vuelta del vigilante ya (en segundo plano: los chequeos van espaciados y pueden tardar)."""
    vigilante.revisar_en_segundo_plano()
    return {"ok": True}


@router.post("/{nicho}/cuentas/{plataforma}/{usuario}/grabar")
def grabar(nicho: str, plataforma: str, usuario: str):
    """Grabar ahora sin verificar (el operador ya vio que está en vivo)."""
    cuenta = next((c for c in directos.leer(nicho)["cuentas"]
                   if c["plataforma"] == plataforma and c["usuario"] == usuario), None)
    if not cuenta:
        raise HTTPException(404, f"@{usuario} no está en los directos de este cliente")
    if vigilante.activa(nicho, cuenta):
        raise HTTPException(409, f"@{usuario} ya se está grabando")
    try:
        tipos_directo.obtener(plataforma)
    except tipos_directo.DirectoError as e:
        raise _error(e)
    directos.quitar_pausa(STREAM_DATA, nicho, plataforma, usuario)   # CLIP-92: el operador decide grabar de nuevo
    return {"pid": vigilante.lanzar_grabador(nicho, cuenta, verificar=False)}


class ConfigNube(BaseModel):
    modo: str | None = None
    dia_h: float | None = None
    mes_h: float | None = None
    total_h: float | None = None
    total_gb: float | None = None


@router.put("/nube")
def configurar_nube(body: ConfigNube):
    """CLIP-156: quién graba (auto | pc | nube) y los límites de la nube."""
    try:
        return nube.guardar_configuracion(body.model_dump())
    except ValueError as e:
        raise _error(e)


@router.get("/capturas/{carpeta}/trozos/{trozo}/video")
def ver_trozo(carpeta: str, trozo: str):
    try:
        return FileResponse(lista.video(carpeta, trozo), media_type="video/mp4")
    except FileNotFoundError:
        raise HTTPException(404, "Ese video ya no está en la PC")


@router.get("/capturas/{carpeta}/miniatura")
def ver_miniatura(carpeta: str):
    try:
        return FileResponse(lista.miniatura(carpeta), media_type="image/jpeg",
                            headers={"Cache-Control": "max-age=3600"})
    except FileNotFoundError:
        raise HTTPException(404, "Ese directo no tiene miniatura")


class PedidoProceso(BaseModel):
    trozos: list[str] | None = None   # None = todos


@router.post("/capturas/{carpeta}/procesar")
def procesar(carpeta: str, body: PedidoProceso | None = None):
    """CLIP-156: manda al pipeline un directo que no pasa solo, entero o solo los trozos elegidos (CLIP-162)."""
    try:
        nube.pedir_proceso(carpeta, body.trozos if body else None)
    except ValueError as e:
        raise HTTPException(404, str(e))
    vigilante.procesar_en_segundo_plano()
    return {"ok": True}


@router.post("/capturas/{carpeta}/detener")
def detener(carpeta: str):
    try:
        vigilante.detener_captura(carpeta)
    except tipos_directo.DirectoError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}
