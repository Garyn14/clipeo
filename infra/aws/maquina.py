"""
maquina.py — CLIP-174: la máquina de Clipeo en AWS (etapa 2 de docs/NUBE.md).

    python infra/aws/maquina.py crear [--rama main]     # red, rol, máquina y sus horarios; se puede repetir
    python infra/aws/maquina.py estado
    python infra/aws/maquina.py encender | apagar
    python infra/aws/maquina.py correr "comando"        # ejecuta en la máquina con Session Manager (sin SSH)
    python infra/aws/maquina.py guardar-groq            # lo corre el operador: copia la llave del .env de esta PC a AWS, cifrada
    python infra/aws/maquina.py elegir-clave            # lo corre el operador: usuario y contraseña del panel en la nube
    python infra/aws/maquina.py actualizar [--rama main] # código, permisos y servicios al día en la máquina encendida
    python infra/aws/maquina.py copias                  # copias de respaldo guardadas (una por día, 30 días)
    python infra/aws/maquina.py restaurar [FECHA]       # devuelve los datos de una copia; sin fecha, la última
    python infra/aws/maquina.py borrar --si             # borra TODO lo de esta lista, con su disco

Usa siempre el perfil `clipeo` en us-east-2 y solo toca lo que lleva la etiqueta proyecto=clipeo.
Costo: disco de 20 GB (US$ 1,6 al mes, también apagada) y dirección IPv4 (US$ 0,005 por hora encendida).
Anotar cada uso en BITACORA.md.
"""

from __future__ import annotations

import argparse
import datetime
import json
import shlex
import sys
import time

import boto3
from botocore.exceptions import ClientError

REGION, NOMBRE, ZONA = "us-east-2", "clipeo-maquina", "us-east-2a"
ETIQUETAS = [{"Key": "proyecto", "Value": "clipeo"}, {"Key": "Name", "Value": NOMBRE}]
FILTRO = [{"Name": "tag:proyecto", "Values": ["clipeo"]}, {"Name": "tag:Name", "Values": [NOMBRE]}]
IMAGEN = "/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id"
ROL, ROL_HORARIO = "clipeo-maquina-rol", "clipeo-maquina-horario-rol"
# nombre: (hora de Lima, acción, para qué). La máquina se apaga sola al terminar (app/directos/turno.py); lo de las 4 es la red de seguridad
HORARIOS = {"clipeo-maquina-encender": ("01:30", "startInstances", "Enciende la máquina de Clipeo para procesar los directos de la nube"),
            "clipeo-maquina-apagar": ("04:00", "stopInstances", "Red de seguridad: apaga la máquina de Clipeo si no se apagó sola")}
HUELLA = "/clipeo/apps/acceso"      # huella de la contraseña del panel de la nube
VIVA = [{"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}]

sesion = boto3.Session(profile_name="clipeo", region_name=REGION)
ec2, iam, ssm, horarios = (sesion.client(s) for s in ("ec2", "iam", "ssm", "scheduler"))
CUENTA = sesion.client("sts").get_caller_identity()["Account"]
LIMITE = f"arn:aws:iam::{CUENTA}:policy/clipeo-boundary"
CUBO_COPIAS = f"clipeo-respaldos-{CUENTA}"
CUBO_VIDEOS, NICHOS = f"clipeo-videos-{CUENTA}", ("tio_yolu",)      # clientes que ya procesa la máquina
CUBO_EDITAR = f"clipeo-editar-{CUENTA}"      # paso de los cortes en Lambda (editar.py)

ARRANQUE = """#!/bin/bash
# Primer encendido: memoria de respaldo, código, Claude Code y el panel como servicio
set -x
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab
timedatectl set-timezone America/Lima
install -d -o ubuntu -g ubuntu /opt/clipeo
sudo -u ubuntu git clone -q --branch %(rama)s https://github.com/Garyn14/clipeo.git /opt/clipeo
sudo -u ubuntu -H bash -c 'curl -fsSL https://claude.ai/install.sh | bash -s %(claude)s'
bash /opt/clipeo/infra/servidor/instalar.sh
echo "instalacion: $?" > /var/log/clipeo-instalacion.txt
"""


def _etiquetar(tipo: str) -> list[dict]:
    return [{"ResourceType": tipo, "Tags": ETIQUETAS}]


def _uno(lista: list) -> dict | None:
    return lista[0] if lista else None


def _maquina() -> dict | None:
    return _uno([i for r in ec2.describe_instances(Filters=FILTRO + VIVA)["Reservations"] for i in r["Instances"]])


def _red() -> tuple[str, str]:
    """(subred, grupo de seguridad), creándolos si faltan. Red propia, separada de la del otro proyecto."""
    vpc = _uno(ec2.describe_vpcs(Filters=FILTRO)["Vpcs"])
    if not vpc:
        vpc = ec2.create_vpc(CidrBlock="10.60.0.0/16", AmazonProvidedIpv6CidrBlock=True, TagSpecifications=_etiquetar("vpc"))["Vpc"]
        ec2.get_waiter("vpc_available").wait(VpcIds=[vpc["VpcId"]])
    vid = vpc["VpcId"]
    for _ in range(30):      # el bloque IPv6 tarda unos segundos
        v = ec2.describe_vpcs(VpcIds=[vid])["Vpcs"][0]
        v6 = next((b["Ipv6CidrBlock"] for b in v.get("Ipv6CidrBlockAssociationSet", []) if b["Ipv6CidrBlockState"]["State"] == "associated"), None)
        if v6:
            break
        time.sleep(2)
    en_red = [{"Name": "vpc-id", "Values": [vid]}]
    puerta = _uno(ec2.describe_internet_gateways(Filters=FILTRO)["InternetGateways"])
    if not puerta:
        puerta = ec2.create_internet_gateway(TagSpecifications=_etiquetar("internet-gateway"))["InternetGateway"]
    if not puerta.get("Attachments"):
        ec2.attach_internet_gateway(InternetGatewayId=puerta["InternetGatewayId"], VpcId=vid)
    subred = _uno(ec2.describe_subnets(Filters=FILTRO + en_red)["Subnets"])
    if not subred:
        subred = ec2.create_subnet(VpcId=vid, CidrBlock="10.60.1.0/24", Ipv6CidrBlock=v6.replace("/56", "/64"),
                                   AvailabilityZone=ZONA, TagSpecifications=_etiquetar("subnet"))["Subnet"]
    rutas = _uno(ec2.describe_route_tables(Filters=FILTRO + en_red)["RouteTables"])
    if not rutas:
        rutas = ec2.create_route_table(VpcId=vid, TagSpecifications=_etiquetar("route-table"))["RouteTable"]
    destinos = {r.get("DestinationCidrBlock") or r.get("DestinationIpv6CidrBlock") for r in rutas["Routes"]}
    for clave, destino in (("DestinationCidrBlock", "0.0.0.0/0"), ("DestinationIpv6CidrBlock", "::/0")):
        if destino not in destinos:
            ec2.create_route(RouteTableId=rutas["RouteTableId"], GatewayId=puerta["InternetGatewayId"], **{clave: destino})
    if not any(a.get("SubnetId") == subred["SubnetId"] for a in rutas["Associations"]):
        ec2.associate_route_table(RouteTableId=rutas["RouteTableId"], SubnetId=subred["SubnetId"])
    grupo = _uno(ec2.describe_security_groups(Filters=FILTRO + en_red)["SecurityGroups"])
    if not grupo:    # sin reglas de entrada: nadie puede conectarse desde fuera
        grupo = ec2.create_security_group(GroupName=NOMBRE, Description="Clipeo: sin entrada desde internet", VpcId=vid,
                                          TagSpecifications=_etiquetar("security-group"))
    return subred["SubnetId"], grupo["GroupId"]


def _rol(nombre: str, servicio: str, permisos: list[dict]) -> None:
    confianza = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": servicio}, "Action": "sts:AssumeRole"}]}
    try:
        iam.get_role(RoleName=nombre)
    except iam.exceptions.NoSuchEntityException:
        iam.create_role(RoleName=nombre, AssumeRolePolicyDocument=json.dumps(confianza), PermissionsBoundary=LIMITE, Tags=ETIQUETAS[:1])
    iam.put_role_policy(RoleName=nombre, PolicyName=nombre,
                        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": permisos}))


def _cubo_de_copias() -> None:
    """Privado, cifrado y con versiones. La máquina puede agregar y leer copias, no borrarlas."""
    s3 = sesion.client("s3")
    try:
        s3.head_bucket(Bucket=CUBO_COPIAS)
    except ClientError:
        s3.create_bucket(Bucket=CUBO_COPIAS, CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.put_public_access_block(Bucket=CUBO_COPIAS, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    s3.put_bucket_encryption(Bucket=CUBO_COPIAS, ServerSideEncryptionConfiguration={
        "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    s3.put_bucket_versioning(Bucket=CUBO_COPIAS, VersioningConfiguration={"Status": "Enabled"})
    s3.put_bucket_tagging(Bucket=CUBO_COPIAS, Tagging={"TagSet": ETIQUETAS[:1]})
    s3.put_bucket_lifecycle_configuration(Bucket=CUBO_COPIAS, LifecycleConfiguration={"Rules": [
        {"ID": "treinta-dias", "Status": "Enabled", "Filter": {"Prefix": ""}, "Expiration": {"Days": 30},
         "NoncurrentVersionExpiration": {"NoncurrentDays": 2}, "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}}]})


def _roles() -> None:
    _rol(ROL, "ec2.amazonaws.com", [
        {"Sid": "SessionManager", "Effect": "Allow", "Resource": "*",
         "Action": ["ssm:UpdateInstanceInformation", "ssmmessages:CreateControlChannel", "ssmmessages:CreateDataChannel",
                    "ssmmessages:OpenControlChannel", "ssmmessages:OpenDataChannel"]},
        {"Sid": "LlavesDeClaudeYGroq", "Effect": "Allow", "Action": "ssm:GetParameters",
         "Resource": [f"arn:aws:ssm:{REGION}:{CUENTA}:parameter/clipeo/apps/{n}" for n in ("claude", "groq", "acceso", "tiktok", "youtube", "facebook")]},
        {"Sid": "GuardarYLeerCopias", "Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"], "Resource": f"arn:aws:s3:::{CUBO_COPIAS}/*"},
        {"Sid": "ListarCopias", "Effect": "Allow", "Action": "s3:ListBucket", "Resource": f"arn:aws:s3:::{CUBO_COPIAS}"},
        {"Sid": "PedirCortes", "Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": f"arn:aws:lambda:{REGION}:{CUENTA}:function:clipeo-editar"},
        # CLIP-180: solo por su alias; así clipeo-api sabe que llama la máquina y solo le acepta clientes que ya pasaron a la nube
        {"Sid": "ManejarSusClientes", "Effect": "Allow", "Action": "lambda:InvokeFunction", "Resource": f"arn:aws:lambda:{REGION}:{CUENTA}:function:clipeo-api:nube"},
        {"Sid": "ArchivosDeLosCortes", "Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"], "Resource": f"arn:aws:s3:::{CUBO_EDITAR}/*"},
        {"Sid": "SaberSiYaSeSubio", "Effect": "Allow", "Action": "s3:ListBucket", "Resource": f"arn:aws:s3:::{CUBO_EDITAR}"},
        {"Sid": "LeerDirectos", "Effect": "Allow", "Action": "s3:GetObject", "Resource": [f"arn:aws:s3:::{CUBO_VIDEOS}/directos/directo_{n}_*" for n in NICHOS]},
        {"Sid": "ListarDirectos", "Effect": "Allow", "Action": "s3:ListBucket", "Resource": f"arn:aws:s3:::{CUBO_VIDEOS}",
         "Condition": {"StringLike": {"s3:prefix": [f"directos/directo_{n}_*" for n in NICHOS]}}},
        {"Sid": "AvisarSiFallan", "Effect": "Allow", "Action": "sns:Publish", "Resource": f"arn:aws:sns:{REGION}:{CUENTA}:clipeo-alertas"}])
    _rol(ROL_HORARIO, "scheduler.amazonaws.com", [
        {"Effect": "Allow", "Action": ["ec2:StartInstances", "ec2:StopInstances"], "Resource": f"arn:aws:ec2:{REGION}:{CUENTA}:instance/*",
         "Condition": {"StringEquals": {"aws:ResourceTag/proyecto": "clipeo"}}}])
    try:
        perfil = iam.get_instance_profile(InstanceProfileName=ROL)["InstanceProfile"]
    except iam.exceptions.NoSuchEntityException:
        perfil = iam.create_instance_profile(InstanceProfileName=ROL, Tags=ETIQUETAS[:1])["InstanceProfile"]
    if not perfil["Roles"]:
        iam.add_role_to_instance_profile(InstanceProfileName=ROL, RoleName=ROL)


def _reintentar(accion, codigos: tuple[str, ...], veces: int = 12):
    """Un rol recién creado tarda unos segundos en existir para los demás servicios."""
    for i in range(veces):
        try:
            return accion()
        except ClientError as e:
            if e.response["Error"]["Code"] not in codigos or i == veces - 1:
                raise
            time.sleep(5)


def _horarios(instancia: str) -> None:
    for nombre, (hora, accion, para) in HORARIOS.items():
        h, minuto = map(int, hora.split(":"))
        conf = dict(Name=nombre, GroupName="clipeo", Description=para, ScheduleExpression=f"cron({minuto} {h} * * ? *)",
                    ScheduleExpressionTimezone="America/Lima", FlexibleTimeWindow={"Mode": "OFF"},
                    Target={"Arn": f"arn:aws:scheduler:::aws-sdk:ec2:{accion}", "RoleArn": f"arn:aws:iam::{CUENTA}:role/{ROL_HORARIO}",
                            "Input": json.dumps({"InstanceIds": [instancia]})})
        try:
            horarios.update_schedule(**conf)
        except horarios.exceptions.ResourceNotFoundException:
            _reintentar(lambda: horarios.create_schedule(**conf), ("ValidationException",))
        print(f"{nombre}: {hora}, hora de Lima")


def crear(rama: str, claude: str) -> None:
    if m := _maquina():
        print(f"Ya existe: {m['InstanceId']} ({m['State']['Name']})")
        return
    subred, grupo = _red()
    _cubo_de_copias()
    _roles()
    imagen = ssm.get_parameters(Names=[IMAGEN])["Parameters"][0]["Value"]
    m = _reintentar(lambda: ec2.run_instances(
        ImageId=imagen, InstanceType="t4g.small", MinCount=1, MaxCount=1,
        IamInstanceProfile={"Name": ROL}, UserData=ARRANQUE % {"rama": rama, "claude": claude},
        CreditSpecification={"CpuCredits": "standard"},      # nunca cobra CPU extra: a lo sumo va más lenta
        MetadataOptions={"HttpTokens": "required", "HttpPutResponseHopLimit": 1},
        InstanceInitiatedShutdownBehavior="stop",
        BlockDeviceMappings=[{"DeviceName": "/dev/sda1", "Ebs": {"VolumeSize": 20, "VolumeType": "gp3", "Encrypted": True, "DeleteOnTermination": True}}],
        NetworkInterfaces=[{"DeviceIndex": 0, "SubnetId": subred, "Groups": [grupo], "AssociatePublicIpAddress": True, "Ipv6AddressCount": 1,
                            "DeleteOnTermination": True}],
        TagSpecifications=[t for r in ("instance", "volume", "network-interface") for t in _etiquetar(r)],
    )["Instances"][0], ("InvalidParameterValue",))
    print(f"Creada: {m['InstanceId']}")
    _horarios(m["InstanceId"])


def _la_maquina() -> dict:
    m = _maquina()
    if not m:
        sys.exit("No hay máquina creada.")
    return m


def estado() -> None:
    m = _la_maquina()
    print(json.dumps({"id": m["InstanceId"], "estado": m["State"]["Name"], "tipo": m["InstanceType"],
                      "encendida_desde": str(m["LaunchTime"]), "tiene_ip_publica": "PublicIpAddress" in m,
                      "ip_privada": m.get("PrivateIpAddress")}, indent=1))


def encender() -> None:
    i = _la_maquina()["InstanceId"]
    ec2.start_instances(InstanceIds=[i])
    ec2.get_waiter("instance_running").wait(InstanceIds=[i])
    print("Encendida")


def apagar() -> None:
    i = _la_maquina()["InstanceId"]
    ec2.stop_instances(InstanceIds=[i])
    ec2.get_waiter("instance_stopped").wait(InstanceIds=[i])
    print("Apagada")


def correr(comando: str, espera_s: int = 100) -> int:
    i = _la_maquina()["InstanceId"]
    c = _reintentar(lambda: ssm.send_command(InstanceIds=[i], DocumentName="AWS-RunShellScript",
                                             Parameters={"commands": [comando]}), ("InvalidInstanceId",))["Command"]["CommandId"]
    fin = time.monotonic() + espera_s
    while time.monotonic() < fin:
        time.sleep(2)
        try:
            r = ssm.get_command_invocation(CommandId=c, InstanceId=i)
        except ssm.exceptions.InvocationDoesNotExist:
            continue
        if r["Status"] not in ("Pending", "InProgress", "Delayed"):
            print(r["StandardOutputContent"], end="")
            if r["StandardErrorContent"]:
                print(r["StandardErrorContent"][-1500:], file=sys.stderr)
            return 0 if r["Status"] == "Success" else 1
    print(f"Sigue corriendo después de {espera_s} s (comando {c})")
    return 2


def guardar_groq() -> None:
    """La llave de Groq de esta PC, a SSM cifrada. Nunca se muestra. La máquina la lee al arrancar el servicio."""
    from pathlib import Path

    from dotenv import dotenv_values
    raiz = Path(__file__).resolve().parents[2]
    valor = next((v.strip() for p in (raiz / "legacy" / ".env", raiz / ".env") if p.exists()
                  for v in [dotenv_values(p).get("GROQ_API_KEY") or ""] if v.strip()), "")
    if not valor:
        sys.exit("No encontré GROQ_API_KEY en el .env de esta PC.")
    ssm.put_parameter(Name="/clipeo/apps/groq", Value=valor, Type="SecureString", Overwrite=True,
                      Description="Groq para la máquina de Clipeo (CLIP-174)")
    print("Guardada en AWS, cifrada. No hace falta copiarla en ningún otro sitio.")


def elegir_clave() -> None:
    """Usuario y contraseña del panel de la nube. La contraseña no sale de esta PC: viaja solo su huella,
    que queda cifrada en AWS para que el botón de encender pueda comprobarla con la máquina apagada."""
    import tempfile
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(raiz), str(raiz / "legacy" / "backend")]
    from app.services import acceso
    from herramientas import acceso as comando
    if _la_maquina()["State"]["Name"] != "running":
        sys.exit("La máquina está apagada. Enciéndela primero: python infra/aws/maquina.py encender")
    with tempfile.TemporaryDirectory() as tmp:
        acceso.ARCHIVO = Path(tmp) / "acceso.json"      # el de esta PC no se toca
        if comando.main() != 0:
            sys.exit(1)
        huella = acceso.ARCHIVO.read_text(encoding="utf-8")
    ssm.put_parameter(Name=HUELLA, Value=huella, Type="SecureString", Overwrite=True)
    rc = correr("cd /opt/clipeo && sudo -u ubuntu .venv/bin/python - <<'P'\n"
                "import os, boto3\n"
                f"v = boto3.client('ssm', region_name='{REGION}').get_parameters(Names=['{HUELLA}'], WithDecryption=True)['Parameters'][0]['Value']\n"
                "fd = os.open('data/acceso.json.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)\n"
                "os.write(fd, v.encode()); os.close(fd); os.replace('data/acceso.json.tmp', 'data/acceso.json')\n"
                "P")
    print("Guardada en la máquina: ya puedes entrar por la página." if rc == 0 else "No se pudo guardar en la máquina: vuelve a intentarlo.")


def actualizar(rama: str) -> int:
    _cubo_de_copias()
    _roles()
    _horarios(_la_maquina()["InstanceId"])
    return correr(f"cd /opt/clipeo && sudo -u ubuntu git fetch -q origin {shlex.quote(rama)} && sudo -u ubuntu git checkout -q -B servidor FETCH_HEAD"
                  " && sudo -u ubuntu git log --oneline -1 && bash infra/servidor/instalar.sh > /var/log/clipeo-instalacion.log 2>&1;"
                  " rc=$?; tail -2 /var/log/clipeo-instalacion.log; exit $rc", 300)


def copias() -> int:
    r = sesion.client("s3").list_objects_v2(Bucket=CUBO_COPIAS, Prefix="diario/")
    for o in r.get("Contents", []):
        print(f"{o['Key'][7:17]}  {o['Size'] / 1e6:.1f} MB  guardada {o['LastModified'].astimezone():%d/%m %H:%M}")
    if not r.get("Contents"):
        print("Todavía no hay copias.")
    return 0


def restaurar(fecha: str | None) -> int:
    if fecha:
        datetime.date.fromisoformat(fecha)      # nada raro llega al comando
    return correr("cd /opt/clipeo && systemctl stop clipeo-respaldo.timer clipeo && "
                  f"sudo -u ubuntu .venv/bin/python infra/servidor/respaldo.py restaurar {fecha or ''}; rc=$?; "
                  "systemctl start clipeo clipeo-respaldo.timer; exit $rc", 300)


def borrar() -> None:
    """Todo lo que crea `crear`, en orden inverso. El disco se borra con la máquina: no hay vuelta atrás. Las copias NO se borran."""
    def quitar(que: str, accion) -> None:
        try:
            accion()
            print("borrado:", que)
        except (iam.exceptions.NoSuchEntityException, horarios.exceptions.ResourceNotFoundException):
            pass
    for h in HORARIOS:
        quitar(h, lambda h=h: horarios.delete_schedule(Name=h, GroupName="clipeo"))
    if m := _maquina():
        ec2.terminate_instances(InstanceIds=[m["InstanceId"]])
        ec2.get_waiter("instance_terminated").wait(InstanceIds=[m["InstanceId"]])
        print("borrada: máquina y disco")
    quitar("rol del perfil", lambda: iam.remove_role_from_instance_profile(InstanceProfileName=ROL, RoleName=ROL))
    quitar("perfil", lambda: iam.delete_instance_profile(InstanceProfileName=ROL))
    for rol in (ROL, ROL_HORARIO):
        quitar(f"permisos de {rol}", lambda: iam.delete_role_policy(RoleName=rol, PolicyName=rol))
        quitar(rol, lambda: iam.delete_role(RoleName=rol))
    for vpc in ec2.describe_vpcs(Filters=FILTRO)["Vpcs"]:
        en_red = FILTRO + [{"Name": "vpc-id", "Values": [vpc["VpcId"]]}]
        for g in ec2.describe_security_groups(Filters=en_red)["SecurityGroups"]:
            ec2.delete_security_group(GroupId=g["GroupId"])
        for s in ec2.describe_subnets(Filters=en_red)["Subnets"]:
            ec2.delete_subnet(SubnetId=s["SubnetId"])
        for t in ec2.describe_route_tables(Filters=en_red)["RouteTables"]:
            ec2.delete_route_table(RouteTableId=t["RouteTableId"])
        for p in ec2.describe_internet_gateways(Filters=FILTRO)["InternetGateways"]:
            for a in p["Attachments"]:
                ec2.detach_internet_gateway(InternetGatewayId=p["InternetGatewayId"], VpcId=a["VpcId"])
            ec2.delete_internet_gateway(InternetGatewayId=p["InternetGatewayId"])
        ec2.delete_vpc(VpcId=vpc["VpcId"])
        print("borrada: red", vpc["VpcId"])


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="accion", required=True)
    c = sub.add_parser("crear")
    c.add_argument("--rama", default="main")
    c.add_argument("--claude", default="2.1.296", help="versión de Claude Code")
    for a in ("estado", "encender", "apagar", "guardar-groq", "elegir-clave"):
        sub.add_parser(a)
    sub.add_parser("copias")
    sub.add_parser("actualizar").add_argument("--rama", default="main")
    sub.add_parser("restaurar").add_argument("fecha", nargs="?", help="AAAA-MM-DD; sin fecha, la última")
    sub.add_parser("correr").add_argument("comando")
    sub.add_parser("borrar").add_argument("--si", action="store_true", help="confirma: borra también el disco")
    a = ap.parse_args()
    if a.accion == "crear":
        crear(a.rama, a.claude)
    elif a.accion == "correr":
        return correr(a.comando)
    elif a.accion == "copias":
        return copias()
    elif a.accion == "actualizar":
        return actualizar(a.rama)
    elif a.accion == "restaurar":
        return restaurar(a.fecha)
    elif a.accion == "borrar":
        if not a.si:
            sys.exit("Borra la máquina con su disco y no se puede deshacer. Si es lo que quieres: borrar --si")
        borrar()
    else:
        {"estado": estado, "encender": encender, "apagar": apagar, "guardar-groq": guardar_groq, "elegir-clave": elegir_clave}[a.accion]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
