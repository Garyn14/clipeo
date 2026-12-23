"""test_panel_clientes.py — CLIP-147/148: clientes de la portada y a qué cliente pertenece cada sesión."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


@pytest.fixture
def servicio(monkeypatch, tmp_path):
    from app.services import clientes
    monkeypatch.setattr(clientes, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(clientes, "INVESTIGACION", tmp_path / "investigacion")
    (tmp_path / "config").mkdir()
    return clientes, tmp_path


def test_orden_pausa_marca_y_cliente_nuevo_al_final(servicio):
    clientes, raiz = servicio
    (raiz / "config/clientes.yaml").write_text(
        "clientes:\n  zeta: {nombre: Zeta}\n  alfa: {nombre: Alfa, en_pausa: true}\n", encoding="utf-8")
    (raiz / "config/marcas.yaml").write_text(
        "marcas:\n  m: {nombre: N, distintivo: D, color: '#fff'}\nnichos:\n  zeta: {marca: m, activa: false}\n",
        encoding="utf-8")
    for nicho, nombre in (("alfa", "Otro"), ("nuevo", "Cliente Nuevo")):
        (raiz / "investigacion" / nicho).mkdir(parents=True)
        (raiz / "investigacion" / nicho / "fuentes.yaml").write_text(f"cliente: {nombre}\n", encoding="utf-8")
    r = clientes.listar()
    assert [(c["nicho"], c["nombre"], c["en_pausa"]) for c in r] == [
        ("zeta", "Zeta", False), ("alfa", "Alfa", True), ("nuevo", "Cliente Nuevo", False)]
    assert r[0]["marca"] == {"nombre": "N", "distintivo": "D", "color": "#fff", "activa": False}
    assert r[1]["marca"] is None


def test_sin_archivos_no_falla(servicio):
    assert servicio[0].listar() == []


def test_clientes_reales_por_la_api():
    from fastapi.testclient import TestClient
    from app.main import app
    r = TestClient(app).get("/config/clientes").json()
    assert [c["nicho"] for c in r][:3] == ["tio_yolu", "zapatillas_peru", "franco_vidal"]


def test_los_archivos_de_ajustes_no_son_canales():
    from app.services import config_scanner
    canales = {c["canal_id"] for c in config_scanner.list_canales()}
    assert {"tio_yolu", "zapatillas_peru", "franco_vidal", "default"} <= canales
    assert not canales & {"marcas", "clientes", "exclusion", "pantalla_partida"}


def test_cliente_de_la_sesion(tmp_path):
    from app.services import state_reader
    captura = tmp_path / "directo_x"
    captura.mkdir()
    (captura / "captura_estado.json").write_text(json.dumps({"nicho": "tio_yolu"}), encoding="utf-8")
    assert state_reader._session_summary(captura, {})["config"] == "tio_yolu"
    (captura / "pipeline_estado.json").write_text(json.dumps({"config": "franco_vidal"}), encoding="utf-8")
    assert state_reader._session_summary(captura, {})["config"] == "franco_vidal"
    vieja = tmp_path / "vieja"
    vieja.mkdir()
    assert state_reader._session_summary(vieja, {})["config"] == ""
