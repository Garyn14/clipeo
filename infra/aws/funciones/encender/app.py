"""
Función clipeo-encender (CLIP-174): enciende la máquina del panel si el usuario y la contraseña son los del panel de la nube.

Está abierta a internet, así que se defiende sola: cuenta los intentos ANTES de comprobar nada (5 por minuto entre todos), compara
contra la huella guardada en SSM y su rol solo puede encender esa máquina. No apaga, no lee datos y no registra lo que recibe.
"""

import base64
import hashlib
import hmac
import json
import os
import time

import boto3
from botocore.exceptions import ClientError

INTENTOS_MAX, VENTANA_S = 5, 60
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024}     # los mismos de app/services/acceso.py
_clientes: dict = {}


def _aws(servicio: str):
    if servicio not in _clientes:
        _clientes[servicio] = boto3.client(servicio)
    return _clientes[servicio]


def _resp(codigo: int, detalle: str, **extra) -> dict:
    return {"statusCode": codigo, "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
            "body": json.dumps({"detail": detalle, **extra}, ensure_ascii=False)}


def _leer(event: dict) -> tuple[str, str] | None:
    try:
        cuerpo = event.get("body") or ""
        if len(cuerpo) > 2000:
            return None
        if event.get("isBase64Encoded"):
            cuerpo = base64.b64decode(cuerpo).decode("utf-8")
        d = json.loads(cuerpo)
        usuario, clave = d["usuario"], d["clave"]
    except (ValueError, KeyError, TypeError):
        return None
    return (usuario, clave) if isinstance(usuario, str) and isinstance(clave, str) and usuario and clave else None


def _pasa_del_limite() -> bool:
    ventana = int(time.time() // VENTANA_S)
    r = _aws("dynamodb").update_item(
        TableName=os.environ["TABLA"], Key={"ventana": {"N": str(ventana)}}, UpdateExpression="ADD intentos :uno SET vence = :v",
        ExpressionAttributeValues={":uno": {"N": "1"}, ":v": {"N": str((ventana + 60) * VENTANA_S)}}, ReturnValues="UPDATED_NEW")
    return int(r["Attributes"]["intentos"]["N"]) > INTENTOS_MAX


def _coincide(usuario: str, clave: str, dato: dict) -> bool:
    huella = hashlib.scrypt(clave.encode("utf-8"), salt=bytes.fromhex(dato["sal"]), **_SCRYPT).hex()
    clave_ok = hmac.compare_digest(huella, dato["huella"])
    usuario_ok = hmac.compare_digest(usuario.strip().lower().encode("utf-8"), dato["usuario"].lower().encode("utf-8"))
    return clave_ok and usuario_ok


def handler(event, _contexto):
    if event.get("requestContext", {}).get("http", {}).get("method") != "POST":
        return _resp(405, "Solo se puede encender con el botón.")
    datos = _leer(event)
    if not datos:
        return _resp(400, "Faltan el usuario o la contraseña.")
    if _pasa_del_limite():
        return _resp(429, "Demasiados intentos. Espera un minuto y vuelve a probar.")
    guardado = _aws("ssm").get_parameters(Names=[os.environ["PARAMETRO"]], WithDecryption=True)["Parameters"]
    if not guardado:
        return _resp(409, "La nube todavía no tiene contraseña. Elígela con: python infra/aws/maquina.py elegir-clave")
    if not _coincide(*datos, json.loads(guardado[0]["Value"])):
        return _resp(401, "Usuario o contraseña incorrectos.")
    try:
        r = _aws("ec2").start_instances(InstanceIds=[os.environ["INSTANCIA"]])
    except ClientError as e:
        if e.response["Error"]["Code"] == "IncorrectInstanceState":
            return _resp(409, "La máquina se está apagando. Prueba de nuevo en un minuto.")
        print("No se pudo encender:", e.response["Error"]["Code"])
        return _resp(502, "AWS no pudo encender la máquina. Prueba de nuevo en unos minutos.")
    ya = r["StartingInstances"][0]["PreviousState"]["Name"] == "running"
    return _resp(200, "La máquina ya estaba encendida." if ya else "Encendiendo.", ya_encendida=ya)
