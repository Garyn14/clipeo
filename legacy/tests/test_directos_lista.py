"""test_directos_lista.py — CLIP-162: estados de la lista de directos, elegir trozos, video y miniatura."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
for ruta in (RAIZ, RAIZ / "backend"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

from app.directos import lista, nube, vigilante  # noqa: E402
from app.services import pipeline_runner  # noqa: E402
from captura import directos  # noqa: E402

CAP = "directo_tio_yolu_yordy_20261227_171837"


@pytest.fixture
def stream(tmp_path, monkeypatch):
    for modulo in (lista, nube, vigilante):
        monkeypatch.setattr(modulo, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(vigilante, "_procesar_activado", lambda *a: True)
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", dict)
    return tmp_path


def captura(stream, n=2, **extra):
    trozos = []
    (stream / CAP).mkdir()
    for i in range(1, n + 1):
        t = f"trozo_{i:03d}"
        (stream / CAP / f"{t}.mp4").write_bytes(b"0123456789")
        trozos.append({"id": t, "archivo": f"{t}.mp4", "bytes": 5_000_000, "estado": "listo",
                       "inicio": f"2026-12-27T17:{i:02d}:00", "fin": f"2026-12-27T17:{i + i:02d}:00"})
    directos.escribir_json(stream / CAP / directos.ARCHIVO_ESTADO, {
        "nicho": "tio_yolu", "plataforma": "tiktok", "usuario": "yordy", "estado": "terminado", "origen": "nube",
        "inicio": "2026-12-27T17:00:00", "trozos": trozos, **extra})


def ver(activas=None):
    (cap,) = directos.capturas(lista.STREAM_DATA)
    return lista.completar(cap, activas or {})


def marcar(stream, monkeypatch, estados: dict, clips=2):
    """Una sesión por trozo con el estado del pipeline indicado."""
    marcas = {}
    for trozo, estado in estados.items():
        sesion = vigilante.sesion_trozo(CAP, trozo)
        marcas[trozo] = {"sesion": sesion}
        if estado != "borrada":
            (stream / sesion / "clips").mkdir(parents=True)
            for i in range(clips):
                (stream / sesion / "clips" / f"clip_{i}.mp4").write_bytes(b"x")
    directos.escribir_json(stream / CAP / vigilante.ARCHIVO_PROCESADOS, marcas)
    monkeypatch.setattr(lista.state_reader, "_session_summary",
                        lambda ruta, activas: {"estado": estados[f"trozo_{ruta.name[-3:]}"]})


def test_por_procesar_y_en_espera_tras_pedirlo(stream):
    captura(stream)
    cap = ver()
    assert cap["situacion"] == "por_procesar" and all(t["procesable"] for t in cap["trozos"])
    nube.pedir_proceso(CAP)
    cap = ver()
    assert cap["situacion"] == "en_espera" and not any(t["procesable"] for t in cap["trozos"])


def test_lo_de_la_pc_pasa_solo_salvo_que_la_cuenta_lo_tenga_apagado(stream, monkeypatch):
    captura(stream, origen=None)
    assert ver()["situacion"] == "en_espera"
    monkeypatch.setattr(vigilante, "_procesar_activado", lambda *a: False)
    assert ver()["situacion"] == "por_procesar"


@pytest.mark.parametrize("estados, esperada", [
    (("corriendo", "finalizado"), "procesando"), (("error", "finalizado"), "fallo"),
    (("incompleto", "finalizado"), "fallo"), (("esperando_revision", "finalizado"), "listo"),
    (("borrada", "finalizado"), "listo")])
def test_situacion_segun_las_sesiones(stream, monkeypatch, estados, esperada):
    captura(stream)
    marcar(stream, monkeypatch, {"trozo_001": estados[0], "trozo_002": estados[1]})
    cap = ver()
    assert cap["situacion"] == esperada
    assert cap["trozos"][1]["clips"] == 2


def test_sin_trozos_o_sin_video_no_ofrece_procesar(stream):
    captura(stream, n=1)
    (stream / CAP / "trozo_001.mp4").unlink()   # el original se mandó a la papelera
    cap = ver()
    assert cap["situacion"] == "vacia" and not cap["trozos"][0]["hay_video"]
    captura_grabando = lista.situacion("grabando", cap["trozos"])
    assert captura_grabando == "grabando"


def test_procesa_solo_los_trozos_elegidos_y_se_pueden_sumar(stream, monkeypatch):
    captura(stream, n=3)
    lanzados = []
    monkeypatch.setattr(pipeline_runner, "launch_trozo", lambda ruta, sesion, nicho: lanzados.append(ruta.name) or "run")
    nube.pedir_proceso(CAP, ["trozo_002"])
    vigilante.procesar_trozos()
    assert lanzados == ["trozo_002.mp4"]
    assert [t["procesable"] for t in ver()["trozos"]] == [True, False, True]
    nube.pedir_proceso(CAP, ["trozo_001"])
    vigilante.procesar_trozos()
    vigilante.procesar_trozos()
    assert lanzados == ["trozo_002.mp4", "trozo_001.mp4"]
    nube.pedir_proceso(CAP)
    vigilante.procesar_trozos()
    assert lanzados[2:] == ["trozo_003.mp4"]


def test_pedido_invalido_y_archivo_de_antes(stream):
    captura(stream)
    for trozos in ([], ["trozo_009"]):
        with pytest.raises(ValueError):
            nube.pedir_proceso(CAP, trozos)
    assert nube.trozos_pedidos(CAP) == set()
    (stream / CAP / nube.FLAG_PROCESAR).write_text("2026-12-27T17:18:38", encoding="utf-8")   # CLIP-156
    assert nube.trozos_pedidos(CAP) is None


@pytest.fixture
def cliente(stream):
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_video_por_partes_y_solo_de_la_captura(stream, cliente):
    captura(stream)
    (stream / CAP / "secreto.txt").write_text("no")
    url = f"/directos/capturas/{CAP}/trozos"
    r = cliente.get(f"{url}/trozo_001/video", headers={"Range": "bytes=2-4"})
    assert (r.status_code, r.content) == (206, b"234")   # el reproductor puede adelantar sin bajar todo
    for malo in (f"{url}/secreto.txt/video", f"{url}/trozo_009/video", "/directos/capturas/otra/trozos/trozo_001/video"):
        assert cliente.get(malo).status_code == 404
    estado = json.loads((stream / CAP / directos.ARCHIVO_ESTADO).read_text(encoding="utf-8"))
    estado["trozos"][0]["archivo"] = "../../fuera.mp4"
    directos.escribir_json(stream / CAP / directos.ARCHIVO_ESTADO, estado)
    assert cliente.get(f"{url}/trozo_001/video").status_code == 404


def test_api_procesar_elegidos(stream, cliente, monkeypatch):
    captura(stream)
    monkeypatch.setattr(vigilante, "procesar_en_segundo_plano", lambda: None)
    url = f"/directos/capturas/{CAP}/procesar"
    assert cliente.post(url, json={"trozos": ["trozo_002"]}).status_code == 200
    assert nube.trozos_pedidos(CAP) == {"trozo_002"}
    assert cliente.post(url).status_code == 200 and nube.trozos_pedidos(CAP) is None
    assert cliente.post("/directos/capturas/directo_no_existe/procesar").status_code == 404


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requiere ffmpeg")
def test_miniatura_se_hace_una_vez(stream, cliente):
    captura(stream, n=1)
    url = f"/directos/capturas/{CAP}/miniatura"
    assert cliente.get(url).status_code == 404   # video ilegible: el panel muestra la fila sin imagen
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x320:r=10:d=2",
                    str(stream / CAP / "trozo_001.mp4")], check=True)
    r = cliente.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    (stream / CAP / "trozo_001.mp4").unlink()
    assert cliente.get(url).status_code == 200
    assert [p.name for p in (stream / CAP).glob("*.jpg")] == ["miniatura.jpg"]
