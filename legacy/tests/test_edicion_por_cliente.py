"""test_edicion_por_cliente.py — CLIP-149: cada cliente puede fijar sus herramientas de edición."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from edicion_video import agent4_video_cutter as a4
from edicion_video import imagen_abajo, logo_ajeno, partida
from edicion_video import marca as mk


@pytest.fixture
def env(tmp_path, monkeypatch):
    ruta = tmp_path / ".env"
    monkeypatch.setattr(mk, "_ENVS", (ruta,))
    for clave in ("TITULO_MARCA", "MARCA_AGUA", "PLACA_FINAL", "PANTALLA_PARTIDA", "IMAGEN_ABAJO", "LOGO_AJENO"):
        monkeypatch.delenv(f"EDICION_{clave}", raising=False)
    return ruta


@pytest.mark.parametrize("modulo,clave", [(partida, "EDICION_PANTALLA_PARTIDA"), (imagen_abajo, "EDICION_IMAGEN_ABAJO"),
                                          (logo_ajeno, "EDICION_LOGO_AJENO")])
def test_el_valor_del_cliente_gana_y_no_toca_a_los_demas(env, modulo, clave):
    env.write_text(f"{clave}__fritz=no\n", encoding="utf-8")
    assert not modulo.activado("fritz") and modulo.activado("yolu") and modulo.activado()
    env.write_text(f"{clave}=no\n{clave}__fritz=si\n", encoding="utf-8")
    assert modulo.activado("fritz") and not modulo.activado("yolu") and not modulo.activado()


def test_al_quitarlo_vuelve_al_general_aunque_siga_en_el_entorno(env, monkeypatch):
    env.write_text("EDICION_LOGO_AJENO__fritz=\n", encoding="utf-8")
    monkeypatch.setenv("EDICION_LOGO_AJENO__fritz", "no")
    assert logo_ajeno.activado("fritz")


def test_herramientas_de_marca_por_cliente(env):
    env.write_text("EDICION_MARCA_AGUA__tio_yolu=no\nEDICION_PLACA_FINAL__tio_yolu=todos\n", encoding="utf-8")
    plan = mk.plan_para("tio_yolu", "s/clip_1")
    assert plan["titulo"] and not plan["marca_agua"] and plan["placa"]


@pytest.mark.parametrize("compilacion", [False, True])
def test_el_cortador_pasa_el_cliente_a_cada_herramienta(env, monkeypatch, tmp_path, compilacion):
    vistos = {}
    monkeypatch.setattr(partida, "partir", lambda *a, nicho=None, **k: vistos.setdefault("partida", nicho) and None)
    monkeypatch.setattr(logo_ajeno, "plan", lambda *a, nicho=None, **k: vistos.setdefault("logo", nicho) and (None, None) or (None, None))
    monkeypatch.setattr(a4, "_duracion_video", lambda *a, **k: 60.0)
    monkeypatch.setattr(a4, "_correr_intentos", lambda *a, **k: False)
    video = tmp_path / "video.mp4"
    video.write_bytes(b"x")
    item = {"clip_id": "c1", "rango_original": {"inicio": "00:01", "fin": "00:09", "duracion_segundos": 8},
            "texto_linea1": "A", "texto_linea2": "B", "layout": "blur"}
    if compilacion:
        item["segmentos"] = [{"inicio": "00:01", "fin": "00:05"}, {"inicio": "00:10", "fin": "00:14"}]
    info = {"width": 1920, "height": 1080, "has_letterbox": True, "bar_height": 420}
    a4.cortar_item(item, video, tmp_path / "s.mp4", tmp_path, nicho="fritz", vid_info=info, font_rel="f.ttf")
    assert vistos == {"partida": "fritz", "logo": "fritz"}


def test_api_guarda_quita_y_valida(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.services import env_manager
    ruta = tmp_path / ".env"
    ruta.write_text("EDICION_PANTALLA_PARTIDA=si\nOTRA=1\n", encoding="utf-8")
    monkeypatch.setattr(env_manager, "ENV_PATH", ruta)
    c, url = TestClient(app), "/config/clientes/zapatillas_peru/edicion"

    def partida_de(filas):
        return next((f["general"], f["propio"]) for f in filas if f["key"] == "EDICION_PANTALLA_PARTIDA")

    assert partida_de(c.get(url).json()) == ("si", "")
    assert partida_de(c.put(url, json={"key": "EDICION_PANTALLA_PARTIDA", "valor": "no"}).json()) == ("si", "no")
    assert partida_de(c.get("/config/clientes/tio_yolu/edicion").json()) == ("si", "")
    assert partida_de(c.put(url, json={"key": "EDICION_PANTALLA_PARTIDA", "valor": ""}).json()) == ("si", "")
    assert "OTRA=1" in ruta.read_text(encoding="utf-8")
    assert c.put(url, json={"key": "EDICION_PANTALLA_PARTIDA", "valor": "quizas"}).status_code == 400
    assert c.put(url, json={"key": "COLAB_AUTH_TOKEN", "valor": "x"}).status_code == 400
    assert c.get("/config/clientes/nadie/edicion").status_code == 404
