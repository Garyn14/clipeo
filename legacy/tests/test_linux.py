"""CLIP-173: lo que cambia al llevar Clipeo a un servidor Linux."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from core.config_local import ruta_guardada  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture()
def sesiones(tmp_path, monkeypatch):
    clip = tmp_path / "sesiones" / "20261228_1" / "clips" / "c1.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"x")
    monkeypatch.setenv("CLIPEO_STREAM_DATA", str(tmp_path / "sesiones"))
    return clip


# ── Rutas anotadas en otra máquina ──────────────────────────

@pytest.mark.parametrize("anotada", [
    r"D:\clipeo\stream_data\20261228_1\clips\c1.mp4",
    r"D:\sacandome de la pobreza\stream_data\20261228_1\clips\c1.mp4",
    "/opt/clipeo/stream_data/20261228_1/clips/c1.mp4",
    r"D:\stream_data\copia\stream_data\20261228_1\clips\c1.mp4",      # manda la última
])
def test_ruta_de_otra_maquina_se_encuentra_aqui(sesiones, anotada):
    assert ruta_guardada(anotada) == sesiones


def test_si_la_ruta_existe_no_se_toca(sesiones, tmp_path):
    otra = tmp_path / "otro" / "stream_data" / "20261228_1" / "clips" / "c1.mp4"
    otra.parent.mkdir(parents=True)
    otra.write_bytes(b"y")
    assert ruta_guardada(str(otra)) == otra


@pytest.mark.parametrize("anotada", [r"D:\videos\c1.mp4", r"D:\clipeo\stream_data\no_esta\c1.mp4",
                                     r"D:\clipeo\stream_data\..\sesiones\20261228_1\clips\c1.mp4", "stream_data"])
def test_lo_que_no_esta_se_devuelve_igual(sesiones, anotada):
    assert ruta_guardada(anotada) == Path(anotada)


def test_el_video_de_un_directo_grabado_en_la_pc(sesiones):
    from edicion_video.agent4_video_cutter import video_de_sesion
    trozo = sesiones.parents[2] / "directos" / "trozo_001.mp4"
    trozo.parent.mkdir()
    trozo.write_bytes(b"x")
    sesion = sesiones.parents[1]
    (sesion / "pipeline_estado.json").write_text(json.dumps({"url": r"D:\clipeo\stream_data\directos\trozo_001.mp4"}), encoding="utf-8")
    assert video_de_sesion(sesion) == trozo

    pytest.importorskip("fastapi")
    from app.services import pipeline_runner
    for url, espera in ((r"D:\clipeo\stream_data\directos\trozo_001.mp4", str(trozo)), ("https://youtu.be/x", "https://youtu.be/x"), ("", "")):
        cmd = pipeline_runner._cmd_sesion("s", {"url": url})
        assert cmd[cmd.index("--video") + 1] == espera


# ── Procesos ────────────────────────────────────────────────

def test_proceso_vivo_muerto_y_numero_repetido():
    pytest.importorskip("fastapi")
    from app.services.pipeline_runner import _pid_vivo
    ahora = datetime.now()
    proc = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        assert _pid_vivo(proc.pid) and _pid_vivo(proc.pid, ahora.isoformat(timespec="seconds"))
        # la corrida empezó ayer y este proceso nació hoy: el número se repitió tras apagar la máquina
        assert not _pid_vivo(proc.pid, (ahora - timedelta(days=1)).isoformat(timespec="seconds"))
    finally:
        proc.communicate(b"\n", timeout=20)
    assert not _pid_vivo(proc.pid)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="los zombis solo existen en Linux")
def test_un_zombi_cuenta_como_terminado():
    pytest.importorskip("fastapi")
    from app.services.pipeline_runner import _pid_vivo
    proc = subprocess.Popen(["true"])
    os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)      # terminó y nadie lo recogió
    try:
        assert not _pid_vivo(proc.pid)
    finally:
        proc.wait()


# ── /api ────────────────────────────────────────────────────

def test_api_es_la_misma_ruta_y_no_se_salta_la_puerta(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from app import main, puerta
    from app.services import acceso
    from starlette.testclient import TestClient
    c = TestClient(main.app, raise_server_exceptions=False, follow_redirects=False)
    assert c.get("/api/health").json() == c.get("/health").json() == {"ok": True}
    assert c.get("/api/runs").status_code == 200
    assert c.get("/apihealth").status_code == 404 and c.get("/api").status_code == 404
    monkeypatch.setattr(acceso, "ARCHIVO", tmp_path / "acceso.json")
    monkeypatch.setattr(acceso, "_cache", None)
    acceso.fijar("gary", "una clave de prueba 7")
    for ruta in ("/api/runs", "/api/config/env", "/api//runs", "/api/api/runs", "/api/health/../runs"):
        assert c.get("http://localhost" + ruta).status_code == 401, ruta
    assert c.get("/api/health").status_code == 200 and c.get("/api/acceso/estado").json()["dentro"] is False
    assert puerta.COOKIE not in c.cookies


# ── Instalación ─────────────────────────────────────────────

def test_dependencias_del_servidor():
    """Todo lo del piloto y el panel, salvo lo pesado (transcribir es siempre en la nube) y lo de pruebas."""
    def nombres(archivo):
        import re
        lineas = (RAIZ / archivo).read_text(encoding="utf-8").splitlines()
        return {re.split(r"[\[<>=]", l.split("#")[0])[0].strip().lower() for l in lineas if l.split("#")[0].strip()}
    pedidas = nombres("legacy/requirements.txt") | nombres("legacy/backend/requirements.txt")
    fuera = {"openai-whisper", "whisperx", "pytest", "requests-mock"}
    assert nombres("requirements-servidor.txt") == pedidas - fuera


def test_el_servidor_nace_cerrado_y_sin_publicar():
    texto = (RAIZ / "infra" / "servidor" / "instalar.sh").read_bytes()
    assert b"\r" not in texto                         # con saltos de Windows, bash no lo ejecuta
    texto = texto.decode("utf-8")
    assert "PANEL_EXIGIR_ACCESO=1" in texto and "CLIPEO_HOST=127.0.0.1\n" in texto
    for motor in ("PUBLICACION_MOTOR", "DIRECTOS_MOTOR", "MEDICION_MOTOR", "REVISION_COLA_MOTOR"):
        assert f"\n{motor}=0\n" in texto


def test_llaves_del_servidor(capsys, tmp_path, monkeypatch):
    """CLIP-174: van a la memoria y nunca se muestran; una mal pegada no rompe el archivo."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("secretos", RAIZ / "infra" / "servidor" / "secretos.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.lineas({"/clipeo/apps/claude": "abc\n", "/clipeo/apps/groq": "x y"}) == "CLAUDE_CODE_OAUTH_TOKEN=abc\n"
    # CLIP-180: las de las apps llegan juntas, cada dato con su nombre
    assert m.lineas({"/clipeo/apps/tiktok": '{"client_key":"k","client_secret":"s","redirect_uri":"https://x.y/z"}',
                     "/clipeo/apps/facebook": "roto"}) == "TIKTOK_CLIENT_KEY=k\nTIKTOK_CLIENT_SECRET=s\nTIKTOK_REDIRECT_URI=https://x.y/z\n"
    boto3 = pytest.importorskip("boto3")
    monkeypatch.setattr(m, "DESTINO", tmp_path / "s.env")

    class Ssm:
        def get_parameters(self, Names, WithDecryption):
            if "/clipeo/apps/tiktok" in Names:      # sin permiso todavía: las otras dos llegan igual
                raise PermissionError
            return {"Parameters": [{"Name": "/clipeo/apps/claude", "Value": "valor-de-prueba"}]}
    monkeypatch.setattr(boto3, "client", lambda *a, **k: Ssm())
    assert m.main() == 0 and m.main() == 0      # al reiniciar se vuelve a escribir
    assert (tmp_path / "s.env").read_text(encoding="utf-8") == "CLAUDE_CODE_OAUTH_TOKEN=valor-de-prueba\n"
    assert "valor-de-prueba" not in capsys.readouterr().out

    def sin_aws(*a, **k):
        raise OSError("sin red")
    monkeypatch.setattr(boto3, "client", sin_aws)
    assert m.main() == 0 and not (tmp_path / "s.env").exists()   # el panel arranca igual
