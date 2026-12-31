"""
Función clipeo-editar (CLIP-175): corta un clip con el código que le manda quien la llama (legacy/edicion_video/corte_remoto.py).

No sabe nada de Clipeo: baja la base (FFmpeg y librerías), el código, la sesión y el video, lanza edicion_video.corte_nube y sube el
clip. Entra y sale todo por direcciones firmadas; su rol solo puede escribir su propio registro. El corte va en un proceso aparte
porque la misma función atiende trabajos con versiones distintas del código, y sin las credenciales de la función.
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
import zipfile
from pathlib import Path

TMP = Path("/tmp")
LIMITE_S = 570


def bajar(url: str, destino: Path) -> None:
    with urllib.request.urlopen(url, timeout=120) as r, open(destino, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def carpeta_fija(tipo: str, ident: str, url: str) -> Path:
    """La base y el código se quedan entre trabajos; solo se conserva la última versión de cada uno."""
    destino = TMP / tipo / ident.replace("/", "_")
    if not (destino / ".listo").exists():
        shutil.rmtree(TMP / tipo, ignore_errors=True)
        destino.mkdir(parents=True)
        z = TMP / f"{tipo}.zip"
        bajar(url, z)
        with zipfile.ZipFile(z) as paquete:
            paquete.extractall(destino)
        z.unlink()
        for b in (destino / "bin").glob("*"):
            b.chmod(0o755)
        (destino / ".listo").touch()
    return destino


def trabajar(ev: dict) -> dict:
    t = time.time()
    base, codigo = carpeta_fija("base", ev["base_id"], ev["base"]), carpeta_fija("codigo", ev["codigo_id"], ev["codigo"])
    pesado = codigo / "legacy/edicion_video/assets/modelos/face_recognition_sface_2021dec.onnx"
    if (base / "modelos" / pesado.name).exists() and not pesado.exists():
        pesado.symlink_to(base / "modelos" / pesado.name)
    (codigo / "legacy" / ".env").write_text(ev["ajustes"], encoding="utf-8")
    w = TMP / "trabajo"
    shutil.rmtree(w, ignore_errors=True)
    w.mkdir()
    video = w / ev["video_nombre"]
    bajar(ev["video"], video)
    os.utime(video, (ev["video_mtime"], ev["video_mtime"]))
    d = {"modo": ev["modo"], "video": str(video)}
    if ev["modo"] == "cortar":
        bajar(ev["sesion"], w / "sesion.zip")
        with zipfile.ZipFile(w / "sesion.zip") as z:
            z.extractall(w / "sesiones")
        carpeta = w / "sesiones" / ev["carpeta"]
        carpeta.mkdir(parents=True, exist_ok=True)
        d.update(item=ev["item"], carpeta=str(carpeta), clip=str(w / ev["clip"]), nicho=ev["nicho"], estilo_titulo=ev["estilo_titulo"])
    (w / "trabajo.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    preparar_s = round(time.time() - t, 1)
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    entorno.update(PATH=os.pathsep.join((f"{base}/bin", os.environ["PATH"])), PYTHONPATH=os.pathsep.join((f"{base}/py", f"{codigo}/legacy")),
                   HOME=str(TMP), PYTHONUTF8="1")
    p = subprocess.run([sys.executable, "-m", "edicion_video.corte_nube", str(w / "trabajo.json")], cwd=w, env=entorno,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=LIMITE_S)
    registro = base64.b64encode(p.stdout[-6000:]).decode()
    if not (w / "resultado.json").exists():
        raise RuntimeError("el corte se cayó: " + p.stdout.decode("utf-8", "replace")[-800:])
    r = json.loads((w / "resultado.json").read_text(encoding="utf-8"))
    if r.get("ok"):
        with open(d["clip"], "rb") as f:
            urllib.request.urlopen(urllib.request.Request(ev["salida"], data=f.read(), method="PUT"), timeout=120).read()
    shutil.rmtree(w, ignore_errors=True)
    return {**r, "preparar_s": preparar_s, "registro": registro}


def handler(ev, _contexto):
    try:
        return trabajar(ev)
    except Exception:  # noqa: BLE001 — quien llama decide: reintenta o corta en su máquina
        error = traceback.format_exc()[-1500:]
        print(error)
        return {"error": error}
