"""
almacen.py — Acceso a los recursos del stack clipeo-publicacion (todos con nombre clipeo-*).

Encargo en DynamoDB (tabla CLIPEO_TABLA, clave `id`):
  version, estado (programado | enviando | terminado | cancelado), hora (ISO UTC), plataforma, nicho,
  titulo, texto, metadatos, duracion_s, publish_id, resultado, mensaje, codigo, cuenta (acción),
  enviada_en, confirmada_en, enviando_desde, recuperacion_pedida, eventos (JSON).
Toda transición es condicional (estado y versión): es lo que impide publicar dos veces.
"""

import json
import os
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

PROGRAMADO, ENVIANDO, TERMINADO, CANCELADO = "programado", "enviando", "terminado", "cancelado"
VERIFICANDO = "verificando"   # CLIP-110: subido, esperando confirmación de la plataforma en otro disparo

_clientes: dict = {}


def cliente(servicio: str):
    if servicio not in _clientes:
        region = os.environ.get("AWS_REGION", "us-east-2")
        if servicio == "s3":   # URLs firmadas: endpoint regional y SigV4 (el global falla la firma fuera de us-east-1)
            _clientes[servicio] = boto3.client(
                "s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
        else:
            _clientes[servicio] = boto3.client(servicio, region_name=region)
    return _clientes[servicio]


def reiniciar_clientes() -> None:
    """Para los tests (moto): clientes nuevos en cada prueba."""
    _clientes.clear()


def _env(clave: str) -> str:
    return os.environ[clave]


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


# ── DynamoDB ─────────────────────────────────────────────────

_NUMEROS = {"version", "duracion_s", "verificaciones", "segundos", "bytes"}


def _a_dynamo(item: dict) -> dict:
    salida = {}
    for k, v in item.items():
        if v is None:
            continue
        if k in _NUMEROS:
            salida[k] = {"N": str(v)}
        elif isinstance(v, bool):
            salida[k] = {"BOOL": v}
        else:
            salida[k] = {"S": v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}
    return salida


def _de_dynamo(item: dict) -> dict:
    salida = {}
    for k, v in item.items():
        if "N" in v:
            n = float(v["N"])
            salida[k] = int(n) if n.is_integer() else n
        elif "BOOL" in v:
            salida[k] = v["BOOL"]
        else:
            salida[k] = v.get("S")
    if salida.get("eventos"):
        salida["eventos"] = json.loads(salida["eventos"])
    return salida


def leer(encargo_id: str) -> dict | None:
    r = cliente("dynamodb").get_item(TableName=_env("CLIPEO_TABLA"), Key={"id": {"S": encargo_id}},
                                     ConsistentRead=True)
    return _de_dynamo(r["Item"]) if "Item" in r else None


def leer_varios(ids: list[str]) -> list[dict]:
    salida = []
    for i in range(0, len(ids), 100):
        pedido = {_env("CLIPEO_TABLA"): {"Keys": [{"id": {"S": x}} for x in ids[i:i + 100]],
                                          "ConsistentRead": True}}
        while pedido:
            r = cliente("dynamodb").batch_get_item(RequestItems=pedido)
            salida += [_de_dynamo(it) for it in r["Responses"].get(_env("CLIPEO_TABLA"), [])]
            pedido = r.get("UnprocessedKeys") or None
    return salida


def crear(item: dict) -> bool:
    """Inserta si no existe. False si ya existía."""
    try:
        cliente("dynamodb").put_item(TableName=_env("CLIPEO_TABLA"), Item=_a_dynamo(item),
                                     ConditionExpression="attribute_not_exists(id)")
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def actualizar(encargo_id: str, campos: dict, condicion: str | None = None, valores: dict | None = None) -> bool:
    """SET de `campos` (None = REMOVE). `condicion` usa :c_* en `valores`. False si la condición no se cumple."""
    sets, quitar, nombres, vals = [], [], {}, {}
    for i, (k, v) in enumerate(campos.items()):
        nombres[f"#k{i}"] = k
        if v is None:
            quitar.append(f"#k{i}")
        else:
            sets.append(f"#k{i} = :v{i}")
            vals[f":v{i}"] = _a_dynamo({k: v})[k]
    expr = ("SET " + ", ".join(sets) if sets else "") + (" REMOVE " + ", ".join(quitar) if quitar else "")
    args = {"TableName": _env("CLIPEO_TABLA"), "Key": {"id": {"S": encargo_id}},
            "UpdateExpression": expr.strip(), "ExpressionAttributeNames": nombres}
    if condicion:
        args["ConditionExpression"] = condicion
        for alias, campo in (("#e", "estado"), ("#v", "version")):
            if alias in condicion:
                nombres[alias] = campo
        for k, v in (valores or {}).items():
            vals[k] = {"N": str(v)} if isinstance(v, int) and not isinstance(v, bool) else {"S": v}
    if vals:
        args["ExpressionAttributeValues"] = vals
    try:
        cliente("dynamodb").update_item(**args)
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def sumar(item_id: str, campos: dict[str, int]) -> None:
    """CLIP-156: contador atómico (ADD): dos grabaciones a la vez no se pisan. Crea el ítem si no existe."""
    cliente("dynamodb").update_item(
        TableName=_env("CLIPEO_TABLA"), Key={"id": {"S": item_id}},
        UpdateExpression="ADD " + ", ".join(f"#k{i} :v{i}" for i in range(len(campos))),
        ExpressionAttributeNames={f"#k{i}": k for i, k in enumerate(campos)},
        ExpressionAttributeValues={f":v{i}": {"N": str(int(v))} for i, v in enumerate(campos.values())})


# ── S3 (videos) ──────────────────────────────────────────────

def clave_video(encargo_id: str) -> str:
    return f"videos/{encargo_id}.mp4"


def url_subida(encargo_id: str, segundos: int = 900) -> str:
    return cliente("s3").generate_presigned_url(
        "put_object", Params={"Bucket": _env("CLIPEO_BUCKET"), "Key": clave_video(encargo_id)},
        ExpiresIn=segundos)


def video_existe(encargo_id: str) -> bool:
    try:
        cliente("s3").head_object(Bucket=_env("CLIPEO_BUCKET"), Key=clave_video(encargo_id))
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def bajar_video(encargo_id: str, destino: str) -> None:
    cliente("s3").download_file(_env("CLIPEO_BUCKET"), clave_video(encargo_id), destino)


def borrar_video(encargo_id: str) -> None:
    cliente("s3").delete_object(Bucket=_env("CLIPEO_BUCKET"), Key=clave_video(encargo_id))


# ── SSM (tokens de cada cuenta) ──────────────────────────────

def parametro_cuenta(plataforma: str, nicho: str) -> str:
    return f"/clipeo/cuentas/{plataforma}/{nicho}"


def guardar_cuenta(plataforma: str, nicho: str, datos: dict) -> None:
    cliente("ssm").put_parameter(Name=parametro_cuenta(plataforma, nicho), Type="SecureString",
                                 Value=json.dumps(datos), Overwrite=True)


def borrar_cuenta(plataforma: str, nicho: str) -> None:
    try:
        cliente("ssm").delete_parameter(Name=parametro_cuenta(plataforma, nicho))
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise


def leer_cuenta(plataforma: str, nicho: str) -> dict | None:
    try:
        r = cliente("ssm").get_parameter(Name=parametro_cuenta(plataforma, nicho), WithDecryption=True)
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterNotFound":
            return None
        raise
    return json.loads(r["Parameter"]["Value"])


def parametro_app(plataforma: str) -> str:
    return f"/clipeo/apps/{plataforma}"


def guardar_app(plataforma: str, datos: dict) -> None:
    """CLIP-110: secretos de la app de la plataforma (para renovar tokens)."""
    cliente("ssm").put_parameter(Name=parametro_app(plataforma), Type="SecureString",
                                 Value=json.dumps(datos), Overwrite=True)


def leer_app(plataforma: str) -> dict | None:
    try:
        r = cliente("ssm").get_parameter(Name=parametro_app(plataforma), WithDecryption=True)
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterNotFound":
            return None
        raise
    return json.loads(r["Parameter"]["Value"])


# ── Scheduler (un disparo por encargo) ───────────────────────

MARGEN_MINIMO = timedelta(minutes=1)


def programar(encargo_id: str, version: int, hora_utc: datetime, nombre: str | None = None,
              entrada: dict | None = None) -> str:
    """Crea o actualiza la programación del encargo. Devuelve la hora efectiva (ISO UTC).
    CLIP-110: `nombre`/`entrada` para otros disparos del mismo encargo (verificaciones)."""
    hora = max(hora_utc, ahora() + MARGEN_MINIMO).replace(microsecond=0)
    args = {
        "Name": nombre or encargo_id,
        "GroupName": _env("CLIPEO_GRUPO"),
        "ScheduleExpression": f"at({hora.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')})",
        "ScheduleExpressionTimezone": "UTC",
        "FlexibleTimeWindow": {"Mode": "OFF"},
        "ActionAfterCompletion": "DELETE",
        "Target": {
            "Arn": _env("CLIPEO_PUBLICADOR_ARN"),
            "RoleArn": _env("CLIPEO_SCHEDULER_ROL_ARN"),
            "Input": json.dumps(entrada or {"id": encargo_id, "version": version}),
            "RetryPolicy": {"MaximumRetryAttempts": 0},
            "DeadLetterConfig": {"Arn": _env("CLIPEO_DLQ_ARN")},
        },
    }
    try:
        cliente("scheduler").update_schedule(**args)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
        cliente("scheduler").create_schedule(**args)
    return iso(hora)


def desprogramar(encargo_id: str) -> None:
    try:
        cliente("scheduler").delete_schedule(Name=encargo_id, GroupName=_env("CLIPEO_GRUPO"))
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceNotFoundException":
            raise


def pedir_recuperacion(encargo_id: str, modo: str = "recuperar") -> None:
    cliente("lambda").invoke(FunctionName=_env("CLIPEO_PUBLICADOR_ARN"), InvocationType="Event",
                             Payload=json.dumps({"id": encargo_id, "modo": modo}).encode())


# ── Alertas (CLIP-112) ───────────────────────────────────────

def avisar(asunto: str, texto: str) -> bool:
    """Publica un aviso en el tema clipeo-alertas (le llega por correo al operador). Nunca lanza:
    un aviso que falla no puede cambiar el resultado de una publicación."""
    tema = os.environ.get("CLIPEO_ALERTAS_ARN")
    if not tema:
        return False
    try:
        cliente("sns").publish(TopicArn=tema, Subject=asunto[:100], Message=texto)
        return True
    except Exception:   # noqa: BLE001
        return False


def mensajes_dlq() -> int:
    r = cliente("sqs").get_queue_attributes(QueueUrl=_env("CLIPEO_DLQ_URL"),
                                            AttributeNames=["ApproximateNumberOfMessages"])
    return int(r["Attributes"].get("ApproximateNumberOfMessages", 0))


# ── SSM (directos vigilados, CLIP-118) ───────────────────────

PARAM_OBJETIVOS = "/clipeo/directos/objetivos"   # {"objetivos": [{nicho, plataforma, usuario}], "latido": ISO}
PARAM_ESTADO = "/clipeo/directos/estado"         # {"tiktok:usuario": true | false | null}


def leer_json(nombre: str) -> dict | None:
    try:
        r = cliente("ssm").get_parameter(Name=nombre)
    except ClientError as e:
        if e.response["Error"]["Code"] == "ParameterNotFound":
            return None
        raise
    return json.loads(r["Parameter"]["Value"])


def guardar_json(nombre: str, datos: dict) -> None:
    """Parámetro estándar (gratis, hasta 4 KB): sin secretos, solo usuarios públicos y estados."""
    cliente("ssm").put_parameter(Name=nombre, Type="String", Overwrite=True,
                                 Value=json.dumps(datos, ensure_ascii=False, separators=(",", ":")))
