"""
pagina.py — CLIP-174: la página del panel en internet (CloudFront), delante de la máquina de maquina.py.

    python infra/aws/pagina.py crear        # cubo, conexión privada con la máquina y distribución; se puede repetir
    python infra/aws/pagina.py publicar     # compila la pantalla y la sube
    python infra/aws/pagina.py estado
    python infra/aws/pagina.py quitar       # la saca de internet (deja de responder); no borra nada

La pantalla sale de un cubo S3 privado y /api/* va a la máquina por la red interna de AWS (VPC origin): la máquina solo acepta
a CloudFront. Perfil `clipeo`. `crear` necesita la política iam/clipeo-pagina-crear.json; lo demás, iam/clipeo-pagina.json.
Anotar cada uso en BITACORA.md.
"""

from __future__ import annotations

import mimetypes
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import maquina  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
NOMBRE, PUERTO = "clipeo-panel", 8000
CUBO = f"clipeo-panel-{maquina.CUENTA}"
cf, s3 = maquina.sesion.client("cloudfront"), maquina.sesion.client("s3")
ETIQUETAS = {"Items": [{"Key": "proyecto", "Value": "clipeo"}]}
# Políticas que administra AWS
SIN_CACHE, CON_CACHE = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad", "658327ea-f89d-4fab-a63d-7e88639e58f6"
TODO_MENOS_HOST, CABECERAS_SEGURAS = "b689b0a8-53d0-40ab-baf2-68738e2966ac", "67f7725c-6f97-4210-82d7-5512b31e9d03"
# Una dirección como /publicaciones no es un archivo: la atiende la pantalla
FUNCION = """function handler(event) {
  var r = event.request;
  if (r.uri.lastIndexOf('.') <= r.uri.lastIndexOf('/')) { r.uri = '/index.html'; }
  return r;
}"""


def _distribucion() -> dict | None:
    for pag in cf.get_paginator("list_distributions").paginate():
        for d in pag["DistributionList"].get("Items", []):
            if d["Comment"] == NOMBRE:
                return d
    return None


def _cubo() -> None:
    try:
        s3.head_bucket(Bucket=CUBO)
    except ClientError:
        s3.create_bucket(Bucket=CUBO, CreateBucketConfiguration={"LocationConstraint": maquina.REGION})
    s3.put_public_access_block(Bucket=CUBO, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    s3.put_bucket_tagging(Bucket=CUBO, Tagging={"TagSet": ETIQUETAS["Items"]})


def _funcion() -> str:
    conf = {"Comment": "Pantalla de una sola pagina", "Runtime": "cloudfront-js-2.0"}
    try:
        f = cf.describe_function(Name=NOMBRE)
    except cf.exceptions.NoSuchFunctionExists:
        f = cf.create_function(Name=NOMBRE, FunctionConfig=conf, FunctionCode=FUNCION.encode())
    cf.publish_function(Name=NOMBRE, IfMatch=f["ETag"])
    return f["FunctionSummary"]["FunctionMetadata"]["FunctionARN"]


def _conexion(m: dict) -> str:
    """Conexión privada de CloudFront con la máquina, y la única entrada que se le abre."""
    arn = f"arn:aws:ec2:{maquina.REGION}:{maquina.CUENTA}:instance/{m['InstanceId']}"
    v = next((x for x in cf.list_vpc_origins()["VpcOriginList"].get("Items", []) if x["Name"] == NOMBRE), None)
    vid = v["Id"] if v else cf.create_vpc_origin(Tags=ETIQUETAS, VpcOriginEndpointConfig={
        "Name": NOMBRE, "Arn": arn, "HTTPPort": PUERTO, "HTTPSPort": 443, "OriginProtocolPolicy": "http-only",
        "OriginSslProtocols": {"Quantity": 1, "Items": ["TLSv1.2"]}})["VpcOrigin"]["Id"]
    for _ in range(90):
        estado = next(x["Status"] for x in cf.list_vpc_origins()["VpcOriginList"]["Items"] if x["Id"] == vid)
        if estado == "Deployed":
            break
        time.sleep(10)
    else:
        sys.exit(f"La conexión privada sigue en estado {estado}: vuelve a correr `crear`.")
    ec2 = maquina.ec2
    en_red = [{"Name": "vpc-id", "Values": [m["VpcId"]]}]
    de_cf = ec2.describe_security_groups(Filters=en_red + [{"Name": "group-name", "Values": ["CloudFront-VPCOrigins-Service-SG"]}])["SecurityGroups"][0]["GroupId"]
    nuestro = m["SecurityGroups"][0]["GroupId"]
    try:     # solo el grupo de CloudFront de esta red, no las direcciones de CloudFront (las usa cualquier cliente de AWS)
        ec2.authorize_security_group_ingress(GroupId=nuestro, IpPermissions=[{
            "IpProtocol": "tcp", "FromPort": PUERTO, "ToPort": PUERTO, "UserIdGroupPairs": [{"GroupId": de_cf, "Description": "Solo CloudFront"}]}])
    except ClientError as e:
        if e.response["Error"]["Code"] != "InvalidPermission.Duplicate":
            raise
    return vid


def _oac() -> str:
    for x in cf.list_origin_access_controls()["OriginAccessControlList"].get("Items", []):
        if x["Name"] == NOMBRE:
            return x["Id"]
    return cf.create_origin_access_control(OriginAccessControlConfig={
        "Name": NOMBRE, "SigningProtocol": "sigv4", "SigningBehavior": "always", "OriginAccessControlOriginType": "s3"})["OriginAccessControl"]["Id"]


def crear() -> None:
    m = maquina._la_maquina()
    _cubo()
    d = _distribucion()
    if not d:
        vid, funcion, oac = _conexion(m), _funcion(), _oac()
        comun = {"ViewerProtocolPolicy": "redirect-to-https", "Compress": True, "ResponseHeadersPolicyId": CABECERAS_SEGURAS}
        leer = {"Quantity": 2, "Items": ["GET", "HEAD"]}
        d = cf.create_distribution_with_tags(DistributionConfigWithTags={"Tags": ETIQUETAS, "DistributionConfig": {
            "CallerReference": NOMBRE, "Comment": NOMBRE, "Enabled": True, "DefaultRootObject": "index.html",
            "PriceClass": "PriceClass_All", "HttpVersion": "http2and3", "IsIPV6Enabled": True,
            "Origins": {"Quantity": 2, "Items": [
                {"Id": "pantalla", "DomainName": f"{CUBO}.s3.{maquina.REGION}.amazonaws.com", "OriginAccessControlId": oac,
                 "S3OriginConfig": {"OriginAccessIdentity": ""}},
                {"Id": "maquina", "DomainName": m["PrivateDnsName"],
                 "VpcOriginConfig": {"VpcOriginId": vid, "OriginReadTimeout": 60, "OriginKeepaliveTimeout": 5}}]},
            "DefaultCacheBehavior": {**comun, "TargetOriginId": "pantalla", "CachePolicyId": CON_CACHE,
                                     "AllowedMethods": {**leer, "CachedMethods": leer},
                                     "FunctionAssociations": {"Quantity": 1, "Items": [{"FunctionARN": funcion, "EventType": "viewer-request"}]}},
            "CacheBehaviors": {"Quantity": 1, "Items": [{**comun, "PathPattern": "/api/*", "TargetOriginId": "maquina",
                "CachePolicyId": SIN_CACHE, "OriginRequestPolicyId": TODO_MENOS_HOST,
                "AllowedMethods": {"Quantity": 7, "Items": ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"], "CachedMethods": leer}}]},
        }})["Distribution"]
    import json
    s3.put_bucket_policy(Bucket=CUBO, Policy=json.dumps({"Version": "2012-10-17", "Statement": [{
        "Sid": "SoloNuestraPagina", "Effect": "Allow", "Principal": {"Service": "cloudfront.amazonaws.com"}, "Action": "s3:GetObject",
        "Resource": f"arn:aws:s3:::{CUBO}/*", "Condition": {"StringEquals": {"AWS:SourceArn": d["ARN"]}}}]}))
    print(f"https://{d['DomainName']}  ({d['Status']})")


def publicar() -> None:
    npx = shutil.which("npx")
    if not npx:
        sys.exit("Falta Node.js (npx) para compilar la pantalla.")
    with tempfile.TemporaryDirectory(prefix="clipeo_panel_") as tmp:
        subprocess.run([npx, "vite", "build", "--mode", "nube", "--outDir", tmp, "--emptyOutDir", "--logLevel", "warn"],
                       cwd=RAIZ / "legacy" / "frontend", check=True)
        archivos = sorted((f for f in Path(tmp).rglob("*") if f.is_file()), key=lambda f: f.name == "index.html")   # el índice, al final
        for f in archivos:
            clave = f.relative_to(tmp).as_posix()
            fijo = clave.startswith("assets/")      # llevan su huella en el nombre: no cambian nunca
            s3.upload_file(str(f), CUBO, clave, ExtraArgs={
                "ContentType": mimetypes.guess_type(f.name)[0] or "application/octet-stream",
                "CacheControl": "public,max-age=31536000,immutable" if fijo else "no-cache"})
    if d := _distribucion():
        cf.create_invalidation(DistributionId=d["Id"], InvalidationBatch={
            "CallerReference": str(time.time()), "Paths": {"Quantity": 1, "Items": ["/index.html"]}})
    print(f"Publicados {len(archivos)} archivos")


def estado() -> None:
    d = _distribucion()
    print(f"https://{d['DomainName']}  {d['Status']}  {'encendida' if d['Enabled'] else 'fuera de internet'}" if d else "No hay página creada.")


def quitar() -> None:
    d = _distribucion() or sys.exit("No hay página creada.")
    c = cf.get_distribution_config(Id=d["Id"])
    c["DistributionConfig"]["Enabled"] = False
    cf.update_distribution(Id=d["Id"], IfMatch=c["ETag"], DistributionConfig=c["DistributionConfig"])
    print("Fuera de internet en unos minutos. Los archivos y la máquina siguen ahí.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    acciones = {"crear": crear, "publicar": publicar, "estado": estado, "quitar": quitar}
    if len(sys.argv) != 2 or sys.argv[1] not in acciones:
        sys.exit(__doc__)
    acciones[sys.argv[1]]()
