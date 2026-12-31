"""CLIP-175: cortar en Lambda con el mismo código, sin perder nunca un clip y sin que viaje un secreto."""

import base64
import importlib.util
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "legacy")]
from edicion_video import agent4_video_cutter as a4  # noqa: E402
from edicion_video import corte_remoto as cr  # noqa: E402
from edicion_video import logo_ajeno, marca  # noqa: E402

ITEM = {"texto_linea1": "UNO", "texto_linea2": "DOS", "rango_original": {"inicio": "00:01", "fin": "00:05"}, "publicar": True}


class Nube:
    """AWS de mentira: guarda lo subido y responde como la función."""

    def __init__(self, fallas=0, ok=True):
        self.cosas, self.eventos, self.fallas, self.ok, self.subidas = {}, [], fallas, ok, []

    def subido_hace(self, clave):
        return 0 if clave in self.cosas else None

    def subir(self, origen, clave):
        self.subidas.append(clave)
        self.cosas[clave] = origen if isinstance(origen, bytes) else Path(origen).read_bytes()

    def bajar(self, clave, destino):
        Path(destino).write_bytes(self.cosas[clave])

    def firmar(self, clave, para="get_object"):
        return clave

    def correr(self, ev):
        self.eventos.append(ev)
        if ev["modo"] == "logo":
            return {"logo": {"huella": [1], "encontrado": {}}}
        if self.fallas:
            self.fallas -= 1
            raise RuntimeError("se cayó")
        if self.ok:
            self.cosas[ev["salida"]] = b"clip de " + ev["clip"].encode()
        return {"ok": self.ok, "meta": {"clip": ev["clip"]}, "corte_s": 1, "registro": base64.b64encode("así".encode()).decode()}


@pytest.fixture
def sesion(tmp_path, monkeypatch):
    s = tmp_path / "directo_x"
    (s / "chunks" / "chunk_001").mkdir(parents=True)
    (s / "chunks" / "chunk_001" / "palabras.json").write_text("[]", encoding="utf-8")
    (s / "metadata.json").write_text("{}", encoding="utf-8")
    (s / "video.mp4").write_bytes(b"video")
    monkeypatch.setattr(cr, "_candados", {})
    monkeypatch.setenv("CORTE_MOTOR", "lambda")
    return s


def _pedir(s, nombre="c_01"):
    return dict(item=ITEM, video=s / "video.mp4", clip_path=s / "clips" / f"{nombre}.mp4", session_dir=s / "chunks" / "chunk_001", nicho="tio_yolu")


def test_apagado_por_defecto(monkeypatch):
    monkeypatch.delenv("CORTE_MOTOR", raising=False)
    assert not cr.activo()
    monkeypatch.setenv("CORTE_MOTOR", "")
    assert not cr.activo()


def test_varios_a_la_vez_suben_el_video_una_vez(sesion, monkeypatch):
    nube = Nube()
    monkeypatch.setattr(cr, "_aws", lambda: nube)
    r = cr.cortar_varios([_pedir(sesion, f"c_{i:02d}") for i in range(12)])
    assert [m["clip"] for _, m in r] == [f"c_{i:02d}.mp4" for i in range(12)]
    assert (sesion / "clips" / "c_07.mp4").read_bytes() == b"clip de c_07.mp4"
    assert sum(k.startswith("trabajo/video/") for k in nube.subidas) == 1 and sum(k.startswith("codigo/") for k in nube.subidas) == 1
    assert len(list((sesion / "clips").iterdir())) == 12      # sin restos a medias


def test_reintenta_y_si_no_se_corta_aqui(sesion, monkeypatch):
    una, dos, mala = Nube(fallas=1), Nube(fallas=2), Nube(ok=False)
    for nube, esperado in ((una, True), (dos, False), (mala, False)):
        monkeypatch.setattr(cr, "_aws", lambda n=nube: n)
        assert (cr.cortar(**_pedir(sesion)) is not None) is esperado

    def sin_red():
        raise OSError("sin red")
    monkeypatch.setattr(cr, "_aws", sin_red)
    assert cr.cortar(**_pedir(sesion)) is None


def test_un_corte_fallido_no_pisa_el_clip_que_ya_habia(sesion, monkeypatch):
    (sesion / "clips").mkdir()
    (sesion / "clips" / "c_01.mp4").write_bytes(b"el de antes")
    monkeypatch.setattr(cr, "_aws", lambda: Nube(fallas=2))
    assert cr.cortar(**_pedir(sesion)) is None
    assert (sesion / "clips" / "c_01.mp4").read_bytes() == b"el de antes"


def test_el_logo_se_busca_una_vez_por_video(sesion, monkeypatch):
    st = (sesion / "video.mp4").stat()
    monkeypatch.setattr(logo_ajeno, "activado", lambda n=None: True)
    nube = Nube()
    bueno = nube.correr
    monkeypatch.setattr(nube, "correr", lambda ev: {"logo": {"huella": [logo_ajeno.VERSION, st.st_size, int(st.st_mtime)], "encontrado": {}}}
                        if ev["modo"] == "logo" and not nube.eventos.append(ev) else bueno(ev))
    monkeypatch.setattr(cr, "_aws", lambda: nube)
    cr.cortar_varios([_pedir(sesion, f"c_{i}") for i in range(4)])
    assert [e["modo"] for e in nube.eventos].count("logo") == 1
    assert (sesion / "logo_ajeno.json").exists()


def test_solo_viajan_los_ajustes_de_edicion(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("GROQ_API_KEY=secreto\nEDICION_MARCA_AGUA__tio_yolu=no\nEDICION_LOGO_AJENO=si\n", encoding="utf-8")
    monkeypatch.setattr(marca, "_ENVS", (env, tmp_path / "no"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "secreto")
    monkeypatch.setenv("CORTE_CRF", "20")
    monkeypatch.setenv("EDICION_LOGO_AJENO", "no")
    texto = cr._ajustes()
    assert "secreto" not in texto and "TOKEN" not in texto and "KEY" not in texto
    assert "EDICION_LOGO_AJENO=si\n" in texto and "EDICION_MARCA_AGUA__tio_yolu=no\n" in texto and "CORTE_CRF=20\n" in texto


def test_el_codigo_que_viaja_no_lleva_env_ni_el_modelo_pesado():
    nombres = [n for n, _ in cr._codigo()]
    assert "legacy/edicion_video/agent4_video_cutter.py" in nombres and "legacy/config/marcas.yaml" in nombres
    assert not [n for n in nombres if ".env" in n or "sface" in n or "__pycache__" in n or n.startswith("legacy/data")]


def test_run_agent_corta_aqui_solo_los_que_fallaron(sesion, monkeypatch):
    (sesion / "chunks" / "chunk_001" / "contenido.json").write_text(json.dumps({"contenido": [ITEM, ITEM, ITEM]}), encoding="utf-8")
    monkeypatch.setattr(cr, "cortar_varios", lambda t: [(True, _meta(k["clip_path"].name)) if i != 1 else None for i, k in enumerate(t)])
    monkeypatch.setattr(a4, "_detect_video_info", lambda v: {"width": 1080, "height": 1920, "has_letterbox": False, "bar_height": 0})
    aqui = []

    def local(item, video, clip, *a, remoto=True, **k):
        aqui.append((clip.name, remoto))
        return True, _meta(clip.name)
    monkeypatch.setattr(a4, "cortar_item", local)
    r = a4.run_agent(str(sesion / "chunks" / "chunk_001" / "contenido.json"), sesion / "video.mp4")
    assert len(r) == 3 and [n for n, _ in aqui] == [r[1]["meta"]["clip"]] and aqui[0][1] is False


def _meta(clip):
    return {"clip": clip, "duracion_segundos": 4, "score": 1, "texto_linea1": "UNO", "texto_linea2": "DOS"}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
def test_la_funcion_corta_un_clip_de_verdad(sesion, tmp_path, monkeypatch):
    """app.py + corte_nube.py con el código empaquetado, como en Lambda; las 'direcciones firmadas' son archivos."""
    pytest.importorskip("cv2")
    import subprocess
    video = sesion / "video.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30:d=6", "-f", "lavfi", "-i", "sine=d=6",
                    "-pix_fmt", "yuv420p", "-preset", "ultrafast", str(video)], check=True)
    spec = importlib.util.spec_from_file_location("editar_app", RAIZ / "infra" / "aws" / "funciones" / "editar" / "app.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    app.TMP = tmp_path / "tmp"
    app.TMP.mkdir()

    class Local(Nube):
        def firmar(self, clave, para="get_object"):
            p = tmp_path / "s3" / clave.replace("/", "_")
            p.parent.mkdir(exist_ok=True)
            if clave in self.cosas:
                p.write_bytes(self.cosas[clave])
            return p.as_uri()

        def correr(self, ev):
            self.eventos.append(ev)
            r = app.handler(json.loads(json.dumps(ev)), None)
            assert "error" not in r, r["error"]
            if ev["modo"] == "cortar":
                self.cosas["listo"] = escrito[-1]
            return r

        def bajar(self, clave, destino):
            Path(destino).write_bytes(self.cosas["listo"])

    escrito, abrir = [], app.urllib.request.urlopen
    monkeypatch.setattr(app.urllib.request, "urlopen",
                        lambda q, timeout=0: abrir(q, timeout=timeout) if isinstance(q, str) else (escrito.append(q.data), io.BytesIO())[1])
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("py/vacio.txt", "")
    nube = Local()
    nube.cosas[cr.BASE] = b.getvalue()
    monkeypatch.setattr(cr, "_aws", lambda: nube)
    ok, meta = cr.cortar(**_pedir(sesion))
    assert ok and meta["texto_linea1"] == "UNO" and (sesion / "clips" / "c_01.mp4").stat().st_size > 10_000
    ok, aqui = a4.cortar_item(ITEM, video, sesion / "clips" / "aqui.mp4", sesion / "chunks" / "chunk_001", nicho="tio_yolu", remoto=False)
    assert ok and {k: v for k, v in meta.items() if k not in ("clip", "estilo_titulo")} == {
        k: v for k, v in aqui.items() if k not in ("clip", "estilo_titulo")}
