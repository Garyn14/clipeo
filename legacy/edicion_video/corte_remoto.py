"""
corte_remoto.py — CLIP-175: corta los clips en Lambda en vez de aquí. Se enciende con CORTE_MOTOR=lambda (en la nube);
sin eso, nada cambia.

Cada trabajo lleva a la función `clipeo-editar` este mismo código y su configuración, así que Lambda corta igual que esta
máquina aunque se acabe de actualizar. El video se sube una vez y lo comparten todos sus clips. Todo pasa por un cubo
privado con direcciones firmadas: la función no tiene permisos sobre nada.

Cualquier falla devuelve None y el corte se hace aquí: más lento, pero no se pierde el clip.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LEGACY = Path(__file__).resolve().parent.parent
FUNCION, REGION, BASE = "clipeo-editar", "us-east-2", "base/base-1.zip"
A_LA_VEZ, INTENTOS, ESPERA_S = 10, 2, 620
# Lo que necesita un corte. El modelo pesado de caras va en la base (infra/aws/editar.py), no aquí.
CODIGO = ("edicion_video/**/*", "core/*.py", "config/marcas.yaml", "config/pantalla_partida.yaml", "contexto/entidades/*.yaml",
          "investigacion/__init__.py", "investigacion/comun.py", "investigacion/*/referencias.yaml")
SIN = {"__pycache__", "face_recognition_sface_2021dec.onnx"}
AJUSTES = re.compile(r"^(EDICION_\w+|CORTE_PRESET|CORTE_CRF|MUSICA_FONDO|ENCUADRE_INTELIGENTE|EXPERIMENTO_TITULO)$")

_candados: dict[str, threading.Lock] = {}
_candado = threading.Lock()
_nube = None


def activo() -> bool:
    return os.environ.get("CORTE_MOTOR", "").strip().lower() == "lambda"


class _Nube:
    """Lo único que habla con AWS."""

    def __init__(self):
        import boto3
        from botocore.config import Config
        s = boto3.Session(profile_name=os.environ.get("CLIPEO_AWS_PERFIL") or None, region_name=REGION)
        self.cubo = os.environ.get("CLIPEO_CUBO_EDITAR") or f"clipeo-editar-{s.client('sts').get_caller_identity()['Account']}"
        self._s3 = s.client("s3", endpoint_url=f"https://s3.{REGION}.amazonaws.com",
                            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}, max_pool_connections=A_LA_VEZ * 2))
        self._lambda = s.client("lambda", config=Config(read_timeout=ESPERA_S, retries={"max_attempts": 0}, tcp_keepalive=True, max_pool_connections=A_LA_VEZ))

    def subido_hace(self, clave: str) -> float | None:
        """Segundos desde que se subió, o None si no está."""
        from botocore.exceptions import ClientError
        try:
            return time.time() - self._s3.head_object(Bucket=self.cubo, Key=clave)["LastModified"].timestamp()
        except ClientError as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return None
            raise

    def subir(self, origen: Path | bytes, clave: str) -> None:
        if isinstance(origen, bytes):
            self._s3.put_object(Bucket=self.cubo, Key=clave, Body=origen)
        else:
            self._s3.upload_file(str(origen), self.cubo, clave)

    def bajar(self, clave: str, destino: Path) -> None:
        self._s3.download_file(self.cubo, clave, str(destino))

    def firmar(self, clave: str, para: str = "get_object") -> str:
        return self._s3.generate_presigned_url(para, Params={"Bucket": self.cubo, "Key": clave}, ExpiresIn=1800)

    def correr(self, evento: dict) -> dict:
        r = self._lambda.invoke(FunctionName=FUNCION, Payload=json.dumps(evento).encode("utf-8"))
        d = json.loads(r["Payload"].read() or b"{}")
        if r.get("FunctionError") or d.get("error"):
            raise RuntimeError(str(d.get("error") or d.get("errorMessage") or "la función falló")[-600:])
        return d


def _aws() -> _Nube:
    global _nube
    with _candado:
        if _nube is None:
            _nube = _Nube()
        return _nube


def _candado_de(clave: str) -> threading.Lock:
    with _candado:
        return _candados.setdefault(clave, threading.Lock())


def _zip(archivos: list[tuple[str, bytes]]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for nombre, dato in archivos:
            z.writestr(zipfile.ZipInfo(nombre, (2020, 1, 1, 0, 0, 0)), dato, zipfile.ZIP_DEFLATED)
    return b.getvalue()


def _codigo() -> list[tuple[str, bytes]]:
    rutas = {p for patron in CODIGO for p in LEGACY.glob(patron) if p.is_file() and not SIN & set(p.parts)}
    return [(f"legacy/{p.relative_to(LEGACY).as_posix()}", p.read_bytes()) for p in sorted(rutas)]


def _ajustes() -> str:
    """Los interruptores de edición, en formato .env. Lista cerrada: nunca viaja una llave."""
    from dotenv import dotenv_values

    from edicion_video.marca import _ENVS
    valores = {k: v for k, v in os.environ.items() if AJUSTES.match(k)}
    for ruta in reversed(_ENVS):      # legacy/.env gana sobre el de la raíz, y los dos sobre el entorno
        if ruta.exists():
            valores.update({k: v for k, v in dotenv_values(ruta).items() if v and AJUSTES.match(k)})
    return "".join(f"{k}={v}\n" for k, v in sorted(valores.items()) if "\n" not in v)


def _subir_codigo(nube: _Nube) -> str:
    archivos = _codigo()
    huella = hashlib.sha256()
    for nombre, dato in archivos:
        huella.update(nombre.encode("utf-8") + hashlib.sha256(dato).digest())
    clave = f"codigo/{huella.hexdigest()[:24]}.zip"
    with _candado_de(clave):
        edad = nube.subido_hace(clave)
        if edad is None or edad > 20 * 86400:      # el cubo lo borra a los 30 días
            nube.subir(_zip(archivos), clave)
    return clave


def _subir_video(nube: _Nube, video: Path) -> str:
    st = video.stat()
    clave = f"trabajo/video/{hashlib.sha256(f'{video.name}|{st.st_size}|{st.st_mtime_ns}'.encode()).hexdigest()[:24]}{video.suffix}"
    edad = nube.subido_hace(clave)
    if edad is None or edad > 12 * 3600:           # el cubo lo borra al día siguiente
        nube.subir(video, clave)
    return clave


def _evento(nube: _Nube, codigo: str, video_clave: str, video: Path, **mas) -> dict:
    return {"base": nube.firmar(BASE), "base_id": BASE, "codigo": nube.firmar(codigo), "codigo_id": codigo, "ajustes": _ajustes(),
            "video": nube.firmar(video_clave), "video_nombre": video.name, "video_mtime": int(video.stat().st_mtime), **mas}


def _buscar_logo(nube: _Nube, codigo: str, video_clave: str, video: Path, sesion: Path, nicho: str | None) -> None:
    """El logo de otra app se busca una vez por video; sin esto, cada clip lo buscaría de nuevo."""
    from edicion_video import logo_ajeno
    st = video.stat()
    huella = [logo_ajeno.VERSION, st.st_size, int(st.st_mtime)]
    if not logo_ajeno.activado(nicho) or logo_ajeno._leer(sesion / "logo_ajeno.json", video.name, huella):
        return
    try:
        dato = nube.correr(_evento(nube, codigo, video_clave, video, modo="logo")).get("logo")
        if dato:
            logo_ajeno._guardar(sesion / "logo_ajeno.json", video.name, dato)
    except Exception as e:  # noqa: BLE001 — cada clip lo buscará por su cuenta
        print(f"         Logo    : no se pudo buscar por adelantado ({type(e).__name__})")


def cortar(item: dict, video: Path, clip_path: Path, session_dir: Path, nicho: str | None = None,
           estilo_titulo: str | None = None) -> tuple[bool, dict] | None:
    """Lo mismo que cortar_item, hecho en Lambda. None = no se pudo: hay que cortarlo aquí."""
    t = time.time()
    try:
        nube = _aws()
        en_chunk = session_dir.parent.name == "chunks"
        sesion = session_dir.parent.parent if en_chunk else session_dir
        codigo = _subir_codigo(nube)
        with _candado_de(str(video)):
            video_clave = _subir_video(nube, video)
            _buscar_logo(nube, codigo, video_clave, video, sesion, nicho)
        relativa = f"{sesion.name}/chunks/{session_dir.name}" if en_chunk else sesion.name
        archivos = [(f"{sesion.name}/{p.name}", p.read_bytes()) for p in sorted(sesion.glob("*.json")) if p.stat().st_size < 20e6]
        if en_chunk and (session_dir / "palabras.json").exists():
            archivos.append((f"{relativa}/palabras.json", (session_dir / "palabras.json").read_bytes()))
        trabajo = f"trabajo/{uuid.uuid4().hex}"
        nube.subir(_zip(archivos), f"{trabajo}/sesion.zip")
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠️  Lambda: {type(e).__name__}: {e} → {clip_path.stem} se corta aquí")
        return None
    for intento in range(1, INTENTOS + 1):
        try:
            r = nube.correr(_evento(nube, codigo, video_clave, video, modo="cortar", sesion=nube.firmar(f"{trabajo}/sesion.zip"),
                                    carpeta=relativa, item=item, clip=clip_path.name, nicho=nicho, estilo_titulo=estilo_titulo,
                                    salida=nube.firmar(f"{trabajo}/clip.mp4", "put_object")))
            if not r.get("ok"):
                print(f"  ⚠️  Lambda no pudo cortar {clip_path.stem} → se corta aquí\n{_registro(r)}")
                return None
            clip_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=clip_path.parent) as tmp:
                nube.bajar(f"{trabajo}/clip.mp4", Path(tmp) / "clip.mp4")
                os.replace(Path(tmp) / "clip.mp4", clip_path)
            print(f"{_registro(r)}\n         Lambda  : {clip_path.stem} en {time.time() - t:.0f} s (corte {r['corte_s']} s)")
            return True, r["meta"]
        except Exception as e:  # noqa: BLE001
            print(f"  ⚠️  Lambda, intento {intento} de {INTENTOS} ({clip_path.stem}): {type(e).__name__}: {e}")
    return None


def _registro(r: dict) -> str:
    return base64.b64decode(r.get("registro") or "").decode("utf-8", "replace").strip()


def cortar_varios(trabajos: list[dict]) -> list[tuple[bool, dict] | None]:
    """Todos a la vez. Devuelve en el mismo orden; None en los que haya que cortar aquí."""
    if not trabajos:
        return []
    with ThreadPoolExecutor(min(A_LA_VEZ, len(trabajos))) as ex:
        return list(ex.map(lambda k: cortar(**k), trabajos))
