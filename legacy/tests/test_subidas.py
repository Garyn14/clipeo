"""test_subidas.py — CLIP-180 (5C): subir el archivo de un video desde Fuentes (sin red ni pipeline real)."""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

import pipeline  # noqa: E402
from app.directos import limpieza, vigilante  # noqa: E402
from app.services import pipeline_runner, state_reader, subidas  # noqa: E402
from investigacion import comun, fuentes_estaticas as fe  # noqa: E402

YT = "Wgu3m1RbO-s"


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """MP4 real de 3 s con imagen y voz de mentira."""
    ruta = tmp_path_factory.mktemp("v") / "entrevista.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=5", "-f", "lavfi", "-i", "sine=frequency=300",
                    "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-y", str(ruta)], check=True)
    return ruta.read_bytes()


@pytest.fixture
def c(tmp_path, monkeypatch):
    stream = tmp_path / "stream_data"
    stream.mkdir()
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    monkeypatch.setenv("CLIPEO_EXCLUSION", str(tmp_path / "ex.yaml"))
    monkeypatch.setenv("DIRECTOS_TRAER", "n")
    monkeypatch.setenv("DIRECTOS_MOTOR", "0")
    monkeypatch.delenv("LIMPIEZA_VIDEOS", raising=False)
    monkeypatch.setattr(fe, "_stream_data", lambda: stream)
    for mod in (subidas, limpieza, state_reader, vigilante):
        monkeypatch.setattr(mod, "STREAM_DATA", stream)
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: {})
    d = comun.carpeta_nicho("n")
    d.mkdir(parents=True)
    (d / "fuentes.yaml").write_text("canales:\n  - {nombre: Canal Propio, url: 'https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx', rol: propio}\n",
                                    encoding="utf-8")
    fe._guardar_historial("n", [{"id": YT, "url": f"https://www.youtube.com/watch?v={YT}", "titulo": "Entrevista", "canal": "Canal Propio",
                                 "rol": "propio", "publicado": "2026-12-20T10:00:00+00:00", "estado": "nuevo", "motivo": "canal propio", "duracion_s": 4}])
    (d / "fuentes_busqueda.json").write_text(json.dumps({"ids": [YT]}))
    from app.main import app
    from app.routers import fuentes

    class Proc:
        def poll(self):
            return None
    lanzados = []
    monkeypatch.setattr(fuentes, "subprocess", SimpleNamespace(Popen=lambda cmd, **kw: lanzados.append(cmd) or Proc(), STDOUT=0, DEVNULL=0))
    monkeypatch.setattr(fuentes.time, "sleep", lambda s: None)
    monkeypatch.setattr(fuentes, "LOGS", tmp_path / "logs")
    cliente = TestClient(app)
    cliente.lanzados, cliente.stream = lanzados, stream
    return cliente


def subir(c, datos, vid=YT, nombre="a.mp4", parte=20_000):
    r = c.post(f"/fuentes/n/subidas/{vid}", json={"nombre": nombre, "bytes": len(datos)})
    assert r.status_code == 200, r.text
    hecho = r.json()["recibido"]
    while hecho < len(datos):
        hecho = c.put(f"/fuentes/n/subidas/{vid}?desde={hecho}", content=datos[hecho:hecho + parte]).json()["recibido"]


def terminar(c, vid=YT, **cuerpo):
    return c.post(f"/fuentes/n/subidas/{vid}/terminar", json=cuerpo)


def test_subir_por_partes_deja_la_sesion_lista_y_procesa(c, video):
    fila = c.get("/fuentes/n").json()["candidatos"][0]
    assert fila["hay_que_subir"] and c.post("/fuentes/n/procesar", json={"ids": [YT]}).status_code == 400 and not c.lanzados
    subir(c, video)
    r = terminar(c)
    assert r.status_code == 200, r.text
    sesion = r.json()["sesion"]
    assert sesion == f"{datetime.now():%Y%m%d}_propio_{YT}"
    assert (c.stream / sesion / "stream_completo.mp4").read_bytes() == video
    ficha = json.loads((c.stream / sesion / "metadata.json").read_text(encoding="utf-8"))
    assert (ficha["title"], ficha["uploader"], ficha["upload_date"], ficha["duration"]) == ("Entrevista", "Canal Propio", "20261220", 3)
    assert c.lanzados[0][-3:] == ["procesar", "n", YT]
    assert not list((c.stream / subidas.CARPETA).iterdir())
    assert not c.get("/fuentes/n").json()["candidatos"][0]["hay_que_subir"]
    assert terminar(c).json()["sesion"] == sesion      # repetir no hace daño


def test_en_la_pc_youtube_no_pide_archivo(c, monkeypatch):
    monkeypatch.setenv("DIRECTOS_MOTOR", "1")
    assert not c.get("/fuentes/n").json()["candidatos"][0]["hay_que_subir"]
    assert c.post("/fuentes/n/procesar", json={"ids": [YT]}).status_code == 200


def test_se_retoma_donde_quedo_y_otro_archivo_empieza_de_cero(c, video):
    datos = {"nombre": "a.mp4", "bytes": len(video)}
    c.post(f"/fuentes/n/subidas/{YT}", json=datos)
    assert c.put(f"/fuentes/n/subidas/{YT}?desde=0", content=video[:1000]).json()["recibido"] == 1000
    assert c.put(f"/fuentes/n/subidas/{YT}?desde=0", content=video[:1000]).json()["recibido"] == 1000    # repetida: no se duplica
    assert c.put(f"/fuentes/n/subidas/{YT}?desde=5000", content=b"x").json()["recibido"] == 1000         # salteada: no entra
    assert terminar(c).status_code == 400 and not c.lanzados
    assert c.post(f"/fuentes/n/subidas/{YT}", json=datos).json()["recibido"] == 1000
    subir(c, video)
    assert terminar(c).status_code == 200
    assert next(c.stream.glob("*_propio_*/stream_completo.mp4")).read_bytes() == video


def test_otro_archivo_reemplaza_lo_que_habia(c, video):
    c.post(f"/fuentes/n/subidas/{YT}", json={"nombre": "a.mp4", "bytes": len(video)})
    c.put(f"/fuentes/n/subidas/{YT}?desde=0", content=video[:1000])
    assert c.post(f"/fuentes/n/subidas/{YT}", json={"nombre": "b.mp4", "bytes": 50}).json()["recibido"] == 0
    assert c.put(f"/fuentes/n/subidas/{YT}?desde=0", content=b"x" * 51).status_code == 400


def test_archivo_equivocado_pregunta_y_se_puede_usar_igual(c, video):
    h = fe.leer_historial("n")
    fe._guardar_historial("n", h + [{"id": YT, "duracion_s": 3600}])
    subir(c, video)
    r = terminar(c)
    assert r.status_code == 409 and "3s" in r.json()["detail"] and "1h" in r.json()["detail"] and not c.lanzados
    assert terminar(c, aunque_difiera=True).status_code == 200


def test_lo_que_no_es_video_se_rechaza(c):
    subir(c, b"esto no es un video" * 100)
    r = terminar(c)
    assert r.status_code == 400 and "no es un video" in r.json()["detail"] and not c.lanzados


def test_sin_espacio_no_empieza(c, monkeypatch):
    monkeypatch.setattr(limpieza, "hacer_sitio", lambda n: False)
    r = c.post(f"/fuentes/n/subidas/{YT}", json={"nombre": "a.mp4", "bytes": 10})
    assert r.status_code == 400 and "espacio" in r.json()["detail"]


@pytest.mark.parametrize("vid", ["NOEXISTE", "..%2F..%2Fescape"])
def test_solo_videos_de_la_lista(c, vid):
    assert c.post(f"/fuentes/n/subidas/{vid}", json={"nombre": "a", "bytes": 1}).status_code in (400, 404)
    assert not (c.stream / subidas.CARPETA).exists()


def test_otro_video_sin_enlace_se_procesa_con_el_archivo(c, video, monkeypatch):
    cuerpo = {"titulo": "Grabación", "rol": "propio", "nombre": "a.mp4", "bytes": len(video), "fecha": "2026-12-25"}
    vid = c.post("/fuentes/n/videos", json=cuerpo).json()["id"]
    assert c.post("/fuentes/n/videos", json=cuerpo).json()["id"] == vid       # el mismo archivo no se duplica
    fila = next(f for f in c.get("/fuentes/n").json()["candidatos"] if f["id"] == vid)
    assert fila["hay_que_subir"] and fila["canal"] == "Canal Propio"
    subir(c, video, vid)
    sesion = terminar(c, vid).json()["sesion"]
    corridas = []
    monkeypatch.setenv("DIRECTOS_MOTOR", "1")       # sin turno de la nube
    monkeypatch.setattr(fe, "_lanzar_registrado", lambda cmd, s: corridas.append((cmd, s)) or ("r", 0))
    assert fe.procesar("n", [vid])[0]["estado"] == "procesado"
    cmd, s = corridas[0]
    assert s == sesion and cmd[cmd.index("--video") + 1] == str(c.stream / sesion / "stream_completo.mp4")
    assert c.post("/fuentes/n/videos", json=cuerpo).status_code == 400        # ya se procesó


def test_otro_video_con_enlace_reconoce_el_de_la_lista(c):
    cuerpo = {"titulo": "x", "rol": "propio", "nombre": "a.mp4", "bytes": 5}
    for link in (f"https://youtu.be/{YT}?t=3", f"https://www.youtube.com/watch?v={YT}&list=1", f"https://youtube.com/shorts/{YT}"):
        assert c.post("/fuentes/n/videos", json={**cuerpo, "link": link}).json()["id"] == YT


@pytest.mark.parametrize("cambio", [{"titulo": " "}, {"rol": "medios"}, {"rol": "otro"}, {"link": "no-es-enlace"}, {"fecha": "2026-13-01"}])
def test_otro_video_con_datos_malos(c, cambio):
    cuerpo = {"titulo": "x", "rol": "propio", "nombre": "a.mp4", "bytes": 5, **cambio}
    assert c.post("/fuentes/n/videos", json=cuerpo).status_code == 400


def test_canal_excluido_no_entra(c, monkeypatch):
    monkeypatch.setattr(subidas.exclusion, "motivo", lambda **k: "pidió retiro")
    r = c.post("/fuentes/n/videos", json={"titulo": "x", "rol": "medios", "canal": "Z", "nombre": "a.mp4", "bytes": 5})
    assert r.status_code == 400 and "retiro" in r.json()["detail"]


def test_descartar_o_cancelar_borra_lo_subido(c, video):
    subir(c, video)
    c.delete(f"/fuentes/n/subidas/{YT}")
    assert not list((c.stream / subidas.CARPETA).iterdir())
    subir(c, video)
    sesion = terminar(c).json()["sesion"]
    assert c.post("/fuentes/n/descartar", json={"ids": [YT]}).status_code == 200
    assert not (c.stream / sesion).exists()


def test_descartar_no_toca_una_sesion_ya_procesada(c, video):
    subir(c, video)
    sesion = terminar(c).json()["sesion"]
    (c.stream / sesion / "pipeline_estado.json").write_text("{}")
    subidas.olvidar("n", YT)
    assert (c.stream / sesion / "stream_completo.mp4").exists()


def test_lo_abandonado_se_limpia_y_no_sale_en_sesiones(c, video):
    vieja = c.stream / subidas.CARPETA / "n__viejo"
    vieja.mkdir(parents=True)
    (vieja / "video.mp4").write_bytes(b"x")
    hace = time.time() - subidas.ABANDONADA_S - 60
    for f in (vieja / "video.mp4", vieja):
        os.utime(f, (hace, hace))
    c.post(f"/fuentes/n/subidas/{YT}", json={"nombre": "a.mp4", "bytes": len(video)})
    assert not vieja.exists() and state_reader.list_sessions() == []


def test_el_pipeline_da_la_descarga_por_hecha_y_lee_la_ficha(c, video, monkeypatch):
    subir(c, video)
    sesion = terminar(c).json()["sesion"]
    monkeypatch.setattr(pipeline, "STREAM_DATA", c.stream)
    from transcripcion import video_transcriber
    monkeypatch.setattr(video_transcriber, "estado_transcripcion", lambda *a, **k: {"motor": "groq", "vivo": False, "motivo": "sin llave", "respaldo": None})

    class Cfg:
        def get(self, *a, default=None):
            return default
    url = f"https://www.youtube.com/watch?v={YT}"
    with pytest.raises(SystemExit):      # se detiene antes de transcribir: aquí no hay motor
        pipeline._run_video_chunks(Cfg(), {}, url=url, session_id=sesion)
    estado = json.loads((c.stream / sesion / "pipeline_estado.json").read_text(encoding="utf-8"))
    assert estado["url"] == url and estado["pasos"]["descarga"]["estado"] == "ok"
    assert estado["video"]["titulo"] == "Entrevista" and estado["video"]["canal"] == "Canal Propio"


def test_la_limpieza_incluye_lo_subido_solo_si_ya_se_reviso(c, video, monkeypatch):
    subir(c, video)
    sesion = terminar(c).json()["sesion"]
    archivo = c.stream / sesion / "stream_completo.mp4"
    monkeypatch.setenv("LIMPIEZA_VIDEOS", "1")
    ahora = datetime(2027, 1, 10)
    assert limpieza.limpiar(ahora) == 0 and archivo.exists()
    fin = {"estado": "ok", "fin": (ahora - timedelta(days=3)).isoformat()}
    (c.stream / sesion / "pipeline_estado.json").write_text(json.dumps({"pasos": {"fin": fin}}))
    ajena = c.stream / "20270101_propio_otro"        # descargada, no subida: no se toca
    ajena.mkdir()
    for n, t in (("stream_completo.mp4", "x"), ("metadata.json", "{}"), ("pipeline_estado.json", json.dumps({"pasos": {"fin": fin}}))):
        (ajena / n).write_text(t)
    assert limpieza.limpiar(ahora) == 1 and not archivo.exists() and (ajena / "stream_completo.mp4").exists()


def test_en_la_nube_un_directo_espera_a_un_video_de_fuentes(c, monkeypatch):
    carpeta = c.stream / "directo_n_x_20270101_010101"
    carpeta.mkdir()
    monkeypatch.setattr(vigilante, "MAX_PROCESOS", 1)
    monkeypatch.setattr(vigilante, "pasa_solo", lambda cap: True)
    monkeypatch.setattr(vigilante.directos, "capturas", lambda d: [{"nicho": "n", "carpeta": carpeta.name, "trozos": [
        {"id": "trozo_001", "archivo": "trozo_001.mp4", "estado": "listo", "bytes": 10**9}]}])
    monkeypatch.setattr(pipeline_runner, "launch_trozo", lambda *a: "r")
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: {"20270101_propio_x": "r"})
    assert "espera" in vigilante.procesar_trozos()[0]
    monkeypatch.setenv("DIRECTOS_MOTOR", "1")        # en la PC siguen siendo independientes
    assert "al pipeline" in vigilante.procesar_trozos()[0]


@pytest.mark.skipif(sys.platform == "win32", reason="el turno usa un candado de Linux")
def test_turno_de_la_nube_espera_a_que_no_haya_nada(c, monkeypatch, tmp_path):
    vueltas = [{"a": "r"}, {"a": "r"}, {}]
    monkeypatch.setattr(pipeline_runner, "RUNS_LOG_DIR", tmp_path)
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: vueltas.pop(0))
    monkeypatch.setattr(fe.time, "sleep", lambda s: None)
    with fe._turno():
        assert vueltas == []
