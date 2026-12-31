"""
maquina.py — CLIP-178: apagar la máquina de la nube desde el panel. En la PC no se puede: no hay nada que apagar.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.directos import turno
from app.publicacion import motor

router = APIRouter(prefix="/maquina", tags=["maquina"])


class Apagado(BaseModel):
    aunque_trabaje: bool = False


@router.get("")
def estado():
    puede = turno.se_puede_apagar()
    return {"se_puede_apagar": puede, "trabajando": puede and turno.trabajando(),
            "programando": puede and motor.programar_pendiente()}


@router.post("/apagar")
def apagar(body: Apagado):
    if not turno.se_puede_apagar():
        raise HTTPException(404, "Clipeo no corre en la nube: aquí no hay máquina que apagar.")
    if not body.aunque_trabaje and turno.trabajando():
        raise HTTPException(409, "Clipeo está trabajando en un video. Confirma si quieres apagar de todos modos.")
    if not body.aunque_trabaje and motor.programar_pendiente():
        raise HTTPException(409, "Hay clips aprobados que todavía se están programando. Espera un minuto o confirma si quieres apagar igual.")
    turno.apagar()
    return {"ok": True}
