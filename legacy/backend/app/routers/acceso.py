"""CLIP-172: entrar y salir del panel. La contraseña se elige en la máquina (`python -m herramientas.acceso`)."""

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import puerta
from app.services import acceso

router = APIRouter(prefix="/acceso", tags=["acceso"])


class Entrada(BaseModel):
    usuario: str = Field(max_length=200)
    clave: str = Field(max_length=1000)


@router.get("/estado")
def estado(request: Request, response: Response):
    """Qué mostrar: el panel, la pantalla de entrada o el aviso de que falta elegir la contraseña."""
    response.headers["Cache-Control"] = "no-store"
    hay = acceso.configurado()
    usuario = acceso.usuario_de(puerta.ficha_de(request.headers)) if hay else None
    libre = not hay and puerta.es_local(request.scope) and not acceso.exigido()
    return {"dentro": libre or usuario is not None, "configurado": hay, "usuario": usuario}


@router.post("/entrar")
def entrar(body: Entrada, request: Request, response: Response):
    if not acceso.configurado():
        raise HTTPException(409, "El panel no tiene contraseña todavía: elígela en la máquina con `python -m herramientas.acceso`.")
    try:
        ficha = acceso.entrar(body.usuario, body.clave)
    except acceso.DemasiadosIntentos as e:
        raise HTTPException(429, str(e), headers={"Retry-After": str(e.espera_s)}) from None
    if ficha is None:
        raise HTTPException(401, "El usuario o la contraseña no coinciden.")
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(puerta.COOKIE, ficha, max_age=acceso.DIAS_SESION * 86400, httponly=True, samesite="lax",
                        secure=not puerta.es_local(request.scope), path="/")
    return {"dentro": True}


@router.post("/salir")
def salir(request: Request, response: Response):
    acceso.salir(puerta.ficha_de(request.headers))
    response.delete_cookie(puerta.COOKIE, path="/")
    return {"dentro": False}
