"""
editar.py — CLIP-175: la función que corta los clips en Lambda (etapa 3A de docs/NUBE.md).

    python infra/aws/editar.py crear      # cubo privado, rol y función clipeo-editar; se puede repetir para actualizar
    python infra/aws/editar.py base --ffmpeg CARPETA --librerias CARPETA     # arma y sube FFmpeg y librerías (una vez)
    python infra/aws/editar.py estado
    python infra/aws/editar.py borrar

La base son programas para Linux arm64, y solo se rehace si cambian. Entonces se sube el número de BASE en
legacy/edicion_video/corte_remoto.py:
    --ffmpeg      carpeta con ffmpeg y ffprobe estáticos (BtbN/FFmpeg-Builds, linuxarm64-gpl)
    --librerias   pip install --target CARPETA --platform manylinux_2_28_aarch64 --python-version 3.13 --only-binary=:all:
                  numpy opencv-python-headless Pillow PyYAML python-dotenv

El código de edición NO se publica aquí: viaja con cada trabajo. Perfil `clipeo`. Anotar cada uso en BITACORA.md.
"""

from __future__ import annotations

import argparse
import io
import sys
import tempfile
import zipfile
from pathlib import Path

from botocore.exceptions import ClientError

RAIZ = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(RAIZ / "legacy")]
import maquina  # noqa: E402
from edicion_video.corte_remoto import A_LA_VEZ, BASE, FUNCION  # noqa: E402

ROL, REGISTRO, CUBO = f"{FUNCION}-rol", f"/aws/lambda/{FUNCION}", maquina.CUBO_EDITAR
SOBRAN = ("bin", "share", "yt_dlp")
lam, logs, s3 = (maquina.sesion.client(s) for s in ("lambda", "logs", "s3"))


def _cubo() -> None:
    """Privado y cifrado. Lo de cada trabajo se borra solo al día siguiente; el código, a los 30 días."""
    try:
        s3.head_bucket(Bucket=CUBO)
    except ClientError:
        s3.create_bucket(Bucket=CUBO, CreateBucketConfiguration={"LocationConstraint": maquina.REGION})
    s3.put_public_access_block(Bucket=CUBO, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True})
    s3.put_bucket_encryption(Bucket=CUBO, ServerSideEncryptionConfiguration={
        "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]})
    s3.put_bucket_tagging(Bucket=CUBO, Tagging={"TagSet": maquina.ETIQUETAS[:1]})
    s3.put_bucket_lifecycle_configuration(Bucket=CUBO, LifecycleConfiguration={"Rules": [
        {"ID": i, "Status": "Enabled", "Filter": {"Prefix": p}, "Expiration": {"Days": d},
         "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}} for i, p, d in (("trabajo", "trabajo/", 1), ("codigo", "codigo/", 30))]})


def crear() -> None:
    _cubo()
    r, c = maquina.REGION, maquina.CUENTA
    # Solo su propio registro: los archivos le llegan con direcciones firmadas
    maquina._rol(ROL, "lambda.amazonaws.com", [
        {"Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"], "Resource": f"arn:aws:logs:{r}:{c}:log-group:{REGISTRO}:*"}])
    try:
        logs.create_log_group(logGroupName=REGISTRO)
    except logs.exceptions.ResourceAlreadyExistsException:
        pass
    logs.put_retention_policy(logGroupName=REGISTRO, retentionInDays=14)
    paquete = io.BytesIO()
    with zipfile.ZipFile(paquete, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("app.py", (Path(__file__).parent / "funciones" / "editar" / "app.py").read_bytes())
    # 3008 MB es lo que se midió en la etapa 0: con la mitad tarda el doble y cuesta lo mismo
    conf = {"Role": f"arn:aws:iam::{c}:role/{ROL}", "Handler": "app.handler", "Runtime": "python3.13", "MemorySize": 3008, "Timeout": 600,
            "EphemeralStorage": {"Size": 4096}}
    try:
        lam.get_function(FunctionName=FUNCION)
        lam.update_function_configuration(FunctionName=FUNCION, **conf)
        lam.get_waiter("function_updated_v2").wait(FunctionName=FUNCION)
        lam.update_function_code(FunctionName=FUNCION, ZipFile=paquete.getvalue(), Architectures=["arm64"])
    except lam.exceptions.ResourceNotFoundException:
        maquina._reintentar(lambda: lam.create_function(FunctionName=FUNCION, Code={"ZipFile": paquete.getvalue()}, Architectures=["arm64"],
                                                        Tags={"proyecto": "clipeo"}, **conf), ("InvalidParameterValueException",))
    lam.get_waiter("function_updated_v2").wait(FunctionName=FUNCION)
    lam.put_function_concurrency(FunctionName=FUNCION, ReservedConcurrentExecutions=A_LA_VEZ)     # tope de gasto
    estado()


def base(ffmpeg: Path, librerias: Path) -> None:
    modelo = RAIZ / "legacy/edicion_video/assets/modelos/face_recognition_sface_2021dec.onnx"
    if not modelo.exists():
        sys.exit(f"Falta {modelo} (ver assets/modelos/README.md)")
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "base.zip"
        with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for b in ("ffmpeg", "ffprobe"):
                z.write(ffmpeg / b, f"bin/{b}")
            z.write(modelo, f"modelos/{modelo.name}")
            for p in sorted(librerias.rglob("*")):
                parte = p.relative_to(librerias)
                if p.is_file() and parte.parts[0] not in SOBRAN and "__pycache__" not in parte.parts:
                    z.write(p, f"py/{parte.as_posix()}")
        print(f"Subiendo {ruta.stat().st_size / 1e6:.0f} MB…")
        s3.upload_file(str(ruta), CUBO, BASE)
    estado()


def estado() -> None:
    f = lam.get_function_configuration(FunctionName=FUNCION)
    try:
        b = f"{s3.head_object(Bucket=CUBO, Key=BASE)['ContentLength'] / 1e6:.0f} MB"
    except ClientError:
        b = "FALTA (editar.py base …)"
    print(f"Función {FUNCION}: {f['State']}, {f['MemorySize']} MB, {f['Architectures'][0]} · base {BASE}: {b}")


def borrar() -> None:
    def quitar(accion) -> None:
        try:
            accion()
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("ResourceNotFoundException", "NoSuchEntity", "NoSuchBucket"):
                raise
    quitar(lambda: lam.delete_function(FunctionName=FUNCION))
    quitar(lambda: logs.delete_log_group(logGroupName=REGISTRO))
    quitar(lambda: maquina.iam.delete_role_policy(RoleName=ROL, PolicyName=ROL))
    quitar(lambda: maquina.iam.delete_role(RoleName=ROL))
    quitar(lambda: [s3.delete_object(Bucket=CUBO, Key=o["Key"]) for p in s3.get_paginator("list_objects_v2").paginate(Bucket=CUBO)
                    for o in p.get("Contents", [])])
    quitar(lambda: s3.delete_bucket(Bucket=CUBO))
    print("Quitado. Los clips se vuelven a cortar en la propia máquina.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", choices=("crear", "base", "estado", "borrar"))
    ap.add_argument("--ffmpeg", type=Path)
    ap.add_argument("--librerias", type=Path)
    a = ap.parse_args()
    if a.accion == "base":
        if not (a.ffmpeg and a.librerias):
            ap.error("base necesita --ffmpeg y --librerias")
        base(a.ffmpeg, a.librerias)
    else:
        {"crear": crear, "estado": estado, "borrar": borrar}[a.accion]()
