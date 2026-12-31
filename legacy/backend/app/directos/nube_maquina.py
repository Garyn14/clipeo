"""
nube_maquina.py — CLIP-176: la máquina de AWS trae los directos SOLO LEYENDO el cubo.

Se enciende con DIRECTOS_TRAER=<nichos> (coma), junto a DIRECTOS_MOTOR=0: la máquina no vigila TikTok, no graba y no manda
el latido de "PC encendida". Responde a las mismas preguntas que clipeo-api, pero con el rol de la máquina, que no puede
borrar ni publicar nada. Mientras dure el ensayo la PC también los trae: AWS conserva cada directo 7 días aunque la PC ya
lo tenga (`directos_nube.entregar`).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from app.paths import STREAM_DATA
from captura import directos

REGION, PREFIJO = "us-east-2", "directos/"
CORTADA = timedelta(minutes=20)      # el grabador guarda un pedazo cada 2 min: sin novedades en 20, ya no está grabando
ARCHIVO_TRAIDOS = "_traidos.json"    # lo ya traído no vuelve aunque se borre de la máquina
_s3 = None


def nichos() -> list[str]:
    return [n.strip() for n in os.environ.get("DIRECTOS_TRAER", "").split(",") if n.strip()]


def activa() -> bool:
    return bool(nichos()) and os.environ.get("DIRECTOS_MOTOR", "1") == "0"


def _cliente():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config
        _s3 = boto3.client("s3", region_name=REGION, endpoint_url=f"https://s3.{REGION}.amazonaws.com",
                           config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def _cubo() -> str:
    return os.environ["CLIPEO_CUBO_VIDEOS"]


def _objetos(prefijo: str) -> list[dict]:
    return [o for p in _cliente().get_paginator("list_objects_v2").paginate(Bucket=_cubo(), Prefix=prefijo) for o in p.get("Contents", [])]


def _traidos() -> list[str]:
    return directos.leer_json(STREAM_DATA / ARCHIVO_TRAIDOS) or []


def _capturas() -> list[dict]:
    salida, ya = [], set(_traidos())
    for nicho in nichos():
        ultimo: dict[str, datetime] = {}
        for o in _objetos(f"{PREFIJO}{directos.PREFIJO}{nicho}_"):
            nombre = o["Key"].split("/")[1]
            ultimo[nombre] = max(o["LastModified"], ultimo.get(nombre, o["LastModified"]))
        for nombre, visto in sorted(ultimo.items()):
            if nombre in ya:
                continue
            try:
                estado = json.loads(_cliente().get_object(Bucket=_cubo(), Key=f"{PREFIJO}{nombre}/estado.json")["Body"].read())
            except _cliente().exceptions.NoSuchKey:
                continue
            if estado.get("nicho") != nicho:      # "tio" no debe traer los de "tio_yolu"
                continue
            if estado.get("estado") == "grabando" and datetime.now(timezone.utc) - visto > CORTADA:
                estado.update(estado="interrumpido", motivo="la grabación en la nube se cortó")
            salida.append({**estado, "captura": nombre})
    return salida


def _archivos(captura: str) -> list[dict]:
    base = f"{PREFIJO}{captura}/"
    return sorted(({"nombre": o["Key"][len(base):], "bytes": o["Size"],
                    "url": _cliente().generate_presigned_url("get_object", Params={"Bucket": _cubo(), "Key": o["Key"]}, ExpiresIn=3600)}
                   for o in _objetos(base) if o["Key"].endswith(".flv")), key=lambda a: a["nombre"])


def llamar(accion: str, **datos) -> dict:
    if accion == "directos_nube":
        return {"ok": True, "capturas": _capturas(), "activas": [], "consumo": None}
    if accion == "directo_archivos":
        return {"ok": True, "archivos": _archivos(datos["captura"])}
    if accion == "directo_borrar":      # aquí no se borra nada: solo se anota que ya lo tiene
        directos.escribir_json(STREAM_DATA / ARCHIVO_TRAIDOS, sorted({*_traidos(), datos["captura"]})[-500:])
        return {"ok": True, "borrados": 0}
    raise ValueError(f"la máquina no hace: {accion}")
