"""
encender.py — CLIP-174: el botón de encender de la página del panel.

    python infra/aws/encender.py crear      # tabla de intentos, rol, función y su ruta /encender en la página; se puede repetir
    python infra/aws/encender.py borrar     # quita la ruta y lo demás; la página y la máquina siguen igual

Repetir `crear` si se vuelve a crear la máquina (cambia su identificador). Perfil `clipeo`. Anotar cada uso en BITACORA.md.
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import maquina  # noqa: E402
import pagina  # noqa: E402

NOMBRE, ROL, TABLA, RUTA = "clipeo-encender", "clipeo-encender-rol", "clipeo-encender-intentos", "/encender"
ORIGEN = "encender"
REGISTRO = f"/aws/lambda/{NOMBRE}"
lam, ddb, logs = (maquina.sesion.client(s) for s in ("lambda", "dynamodb", "logs"))
ETIQUETAS = {"proyecto": "clipeo"}


def _tabla() -> None:
    try:
        ddb.create_table(TableName=TABLA, BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "ventana", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "ventana", "AttributeType": "N"}],
                         Tags=[{"Key": k, "Value": v} for k, v in ETIQUETAS.items()])
    except ddb.exceptions.ResourceInUseException:
        return
    ddb.get_waiter("table_exists").wait(TableName=TABLA, WaiterConfig={"Delay": 2})
    ddb.update_time_to_live(TableName=TABLA, TimeToLiveSpecification={"Enabled": True, "AttributeName": "vence"})


def _funcion(instancia: str) -> str:
    """La función al día. Devuelve el dominio de su dirección."""
    r, c = maquina.REGION, maquina.CUENTA
    maquina._rol(ROL, "lambda.amazonaws.com", [
        {"Effect": "Allow", "Action": "ec2:StartInstances", "Resource": f"arn:aws:ec2:{r}:{c}:instance/{instancia}",
         "Condition": {"StringEquals": {"aws:ResourceTag/proyecto": "clipeo"}}},
        {"Effect": "Allow", "Action": "ssm:GetParameters", "Resource": f"arn:aws:ssm:{r}:{c}:parameter{maquina.HUELLA}"},
        {"Effect": "Allow", "Action": "dynamodb:UpdateItem", "Resource": f"arn:aws:dynamodb:{r}:{c}:table/{TABLA}"},
        {"Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"], "Resource": f"arn:aws:logs:{r}:{c}:log-group:{REGISTRO}:*"}])
    try:
        logs.create_log_group(logGroupName=REGISTRO)
    except logs.exceptions.ResourceAlreadyExistsException:
        pass
    logs.put_retention_policy(logGroupName=REGISTRO, retentionInDays=30)
    paquete = io.BytesIO()
    with zipfile.ZipFile(paquete, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("app.py", (Path(__file__).parent / "funciones" / "encender" / "app.py").read_bytes())
    conf = {"Role": f"arn:aws:iam::{c}:role/{ROL}", "Handler": "app.handler", "Runtime": "python3.13", "MemorySize": 512, "Timeout": 15,
            "Environment": {"Variables": {"INSTANCIA": instancia, "PARAMETRO": maquina.HUELLA, "TABLA": TABLA}}}
    try:
        lam.get_function(FunctionName=NOMBRE)
        lam.update_function_configuration(FunctionName=NOMBRE, **conf)
        lam.get_waiter("function_updated_v2").wait(FunctionName=NOMBRE)
        lam.update_function_code(FunctionName=NOMBRE, ZipFile=paquete.getvalue(), Architectures=["arm64"])
    except lam.exceptions.ResourceNotFoundException:
        maquina._reintentar(lambda: lam.create_function(FunctionName=NOMBRE, Code={"ZipFile": paquete.getvalue()}, Architectures=["arm64"],
                                                        Tags=ETIQUETAS, **conf), ("InvalidParameterValueException",))
    lam.get_waiter("function_updated_v2").wait(FunctionName=NOMBRE)
    lam.put_function_concurrency(FunctionName=NOMBRE, ReservedConcurrentExecutions=2)     # tope de gasto si alguien insiste
    try:
        url = lam.get_function_url_config(FunctionName=NOMBRE)["FunctionUrl"]
    except lam.exceptions.ResourceNotFoundException:
        url = lam.create_function_url_config(FunctionName=NOMBRE, AuthType="NONE")["FunctionUrl"]
    # Abierta a propósito: quien decide es la contraseña. AWS pide los dos permisos.
    for sid, extra in (("direccion", {"Action": "lambda:InvokeFunctionUrl", "FunctionUrlAuthType": "NONE"}),
                       ("por-direccion", {"Action": "lambda:InvokeFunction", "InvokedViaFunctionUrl": True})):
        try:
            lam.add_permission(FunctionName=NOMBRE, StatementId=sid, Principal="*", **extra)
        except lam.exceptions.ResourceConflictException:
            pass
    return url.split("//")[1].strip("/")


def _ruta(dominio: str | None) -> None:
    """Pone (o quita, con None) la ruta /encender en la página. De paso, que con la máquina apagada avise en 3 s y no en 30."""
    d = pagina._distribucion() or sys.exit("No hay página creada: primero pagina.py crear.")
    actual = pagina.cf.get_distribution_config(Id=d["Id"])
    c = actual["DistributionConfig"]
    origenes = [o for o in c["Origins"]["Items"] if o["Id"] != ORIGEN]
    rutas = [b for b in c["CacheBehaviors"].get("Items", []) if b["PathPattern"] != RUTA]
    for o in origenes:
        if o["Id"] == "maquina":
            o["ConnectionAttempts"], o["ConnectionTimeout"] = 1, 3
    if dominio:
        origenes.append({"Id": ORIGEN, "DomainName": dominio, "OriginPath": "", "CustomHeaders": {"Quantity": 0}, "CustomOriginConfig": {
            "HTTPPort": 80, "HTTPSPort": 443, "OriginProtocolPolicy": "https-only", "OriginSslProtocols": {"Quantity": 1, "Items": ["TLSv1.2"]},
            "OriginReadTimeout": 30, "OriginKeepaliveTimeout": 5}})
        api = next(b for b in rutas if b["PathPattern"] == "/api/*")
        rutas.append({**api, "PathPattern": RUTA, "TargetOriginId": ORIGEN})
    c["Origins"] = {"Quantity": len(origenes), "Items": origenes}
    c["CacheBehaviors"] = {"Quantity": len(rutas), "Items": rutas}
    pagina.cf.update_distribution(Id=d["Id"], IfMatch=actual["ETag"], DistributionConfig=c)


def crear() -> None:
    m = maquina._la_maquina()
    _tabla()
    _ruta(_funcion(m["InstanceId"]))
    print("Listo: el botón de encender queda activo en la página en unos minutos.")


def borrar() -> None:
    _ruta(None)
    for accion, falta in ((lambda: lam.delete_function(FunctionName=NOMBRE), "ResourceNotFoundException"),
                          (lambda: logs.delete_log_group(logGroupName=REGISTRO), "ResourceNotFoundException"),
                          (lambda: ddb.delete_table(TableName=TABLA), "ResourceNotFoundException"),
                          (lambda: maquina.iam.delete_role_policy(RoleName=ROL, PolicyName=ROL), "NoSuchEntity"),
                          (lambda: maquina.iam.delete_role(RoleName=ROL), "NoSuchEntity")):
        try:
            accion()
        except ClientError as e:
            if e.response["Error"]["Code"] != falta:
                raise
    print("Quitado. La máquina se sigue encendiendo con maquina.py encender.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    acciones = {"crear": crear, "borrar": borrar}
    if len(sys.argv) != 2 or sys.argv[1] not in acciones:
        sys.exit(__doc__)
    acciones[sys.argv[1]]()
