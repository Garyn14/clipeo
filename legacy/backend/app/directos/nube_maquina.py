"""
nube_maquina.py — CLIP-176: la máquina de AWS trae los directos SOLO LEYENDO el cubo.

Se enciende con DIRECTOS_TRAER=<nichos> (coma), junto a DIRECTOS_MOTOR=0: la máquina no vigila TikTok, no graba y no manda
el latido de "PC encendida". Responde a las mismas preguntas que clipeo-api, pero con el rol de la máquina, que no puede
borrar ni publicar nada. Mientras dure el ensayo la PC también los trae: AWS conserva cada directo 7 días aunque la PC ya
lo tenga (`directos_nube.entregar`). Cuando los clientes ya pasaron a la nube (PUBLICACION_AWS_ALIAS), la máquina además le cuenta a
clipeo-api qué directos ya tiene y qué cuentas vigilar.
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


def avisar(accion: str, **datos) -> bool:
    """CLIP-180: por clipeo-api, solo cuando los clientes de esta máquina ya pasaron a la nube. Un fallo no frena nada."""
    if not os.environ.get("PUBLICACION_AWS_ALIAS"):
        return False
    from app.publicacion.remoto_aws import EjecutorAws
    try:
        r = EjecutorAws()._llamar(accion, **datos)
    except Exception as e:  # noqa: BLE001
        r = {"error": type(e).__name__}
    if not r.get("ok"):
        print(f"[NUBE] AWS no aceptó {accion}: {r.get('mensaje') or r.get('error')}", flush=True)
    return bool(r.get("ok"))


_cuentas_enviadas: list | None = None


def enviar_cuentas() -> None:
    """Las cuentas de directo que se agregan o quitan en esta máquina llegan al vigía de AWS. Solo si cambiaron."""
    global _cuentas_enviadas
    actuales = [{"nicho": n, "plataforma": c["plataforma"], "usuario": c["usuario"]} for n, c in directos.cuentas_activas() if n in nichos()]
    if actuales != _cuentas_enviadas and avisar("directos", objetivos=actuales):
        _cuentas_enviadas = actuales


def llamar(accion: str, **datos) -> dict:
    if accion == "directos_nube":
        return {"ok": True, "capturas": _capturas(), "activas": [], "consumo": None}
    if accion == "directo_archivos":
        return {"ok": True, "archivos": _archivos(datos["captura"])}
    if accion == "directo_borrar":      # aquí no se borra nada: solo se anota que ya lo tiene
        directos.escribir_json(STREAM_DATA / ARCHIVO_TRAIDOS, sorted({*_traidos(), datos["captura"]})[-500:])
        avisar("directo_borrar", captura=datos["captura"])      # AWS lo guarda 7 días más, por si hay que traerlo otra vez
        avisar("directos_nube")      # y de paso borra los que ya cumplieron ese plazo
        return {"ok": True, "borrados": 0}
    raise ValueError(f"la máquina no hace: {accion}")
