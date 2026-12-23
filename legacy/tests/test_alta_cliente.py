"""test_alta_cliente.py — CLIP-152: crear un cliente desde el panel."""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from contexto.context_loader import ContextLoader  # noqa: E402

DATOS = {"nombre": "Doña Ñata", "descripcion": "Cocinera de Lima.\nVende menú: \"a 10 soles\""}


@pytest.fixture
def alta(monkeypatch, tmp_path):
    from app.services import alta, clientes
    for modulo in (alta, clientes):
        monkeypatch.setattr(modulo, "CONFIG_DIR", tmp_path / "config")
        monkeypatch.setattr(modulo, "INVESTIGACION", tmp_path / "investigacion")
    monkeypatch.setattr(alta, "CONTEXTO_DIR", tmp_path / "contexto")
    for d in ("config", "investigacion", "contexto/nichos", "contexto/entidades"):
        (tmp_path / d).mkdir(parents=True)
    return alta


def _archivos(raiz):
    return sorted(p.relative_to(raiz).as_posix() for p in raiz.rglob("*") if p.is_file())


def test_crea_un_cliente_que_el_pipeline_puede_cargar(alta, tmp_path):
    r = alta.crear(**DATOS, venta="Menús y catering", palabras_clave=["Ñata", "doña ñata", " "],
                   reglas="No mostrar a sus hijos\n\nNada de política", tiktok="@nata.clips")
    assert (r["nicho"], r["nombre"], r["en_pausa"]) == ("dona_nata", "Doña Ñata", False)
    cfg = ContextLoader(str(tmp_path / "contexto")).load_nicho("dona_nata")
    assert cfg["personajes"] == [{"id": "dona_nata", "nombres": ["Doña Ñata"]}]
    assert cfg["objetivo"] == {"viralidad": True, "venta": "Menús y catering"}
    assert "#donanata" in cfg["contenido"]["hashtags_base"]
    for texto in ("Doña Ñata", '"a 10 soles"', "- No mostrar a sus hijos\n- Nada de política"):
        assert texto in cfg["contenido"]["prompt"]
    todo = "".join((tmp_path / a).read_text(encoding="utf-8") for a in _archivos(tmp_path))
    assert "[[" not in todo
    fuentes = yaml.safe_load((tmp_path / "investigacion/dona_nata/fuentes.yaml").read_text(encoding="utf-8"))
    assert fuentes["canales"] == [] and fuentes["palabras_clave"] == ["doña ñata", "ñata"]
    perfil = yaml.safe_load((tmp_path / "contexto/nichos/dona_nata.yaml").read_text(encoding="utf-8"))
    assert perfil["publicacion"]["tiktok_perfil"] == "@nata.clips"
    assert not (tmp_path / "investigacion/dona_nata/directos.yaml").exists()      # no vigila directos solo


def test_lo_que_falta(alta, tmp_path):
    alta.crear(**DATOS)
    assert alta.pendientes("dona_nata") == {"canales": 0, "perfil_basico": True, "memoria": False}
    (tmp_path / "investigacion/dona_nata/referencias.yaml").write_text("x: 1", encoding="utf-8")
    assert alta.pendientes("dona_nata")["memoria"] is True


@pytest.mark.parametrize("cambio,mensaje", [
    ({"nombre": "  "}, "al menos 3"), ({"nombre": "Con"}, "al menos 3"), ({"nombre": "../.."}, "al menos 3"),
    ({"nombre": "x" * 61}, "muy largo"), ({"descripcion": " \n "}, "quién es"),
    ({"tiktok": "https://tiktok.com/@x"}, "solo el usuario"),
])
def test_datos_invalidos_no_crean_nada(alta, tmp_path, cambio, mensaje):
    with pytest.raises(alta.AltaError, match=mensaje):
        alta.crear(**{**DATOS, **cambio})
    assert _archivos(tmp_path) == []


@pytest.mark.parametrize("nombre", ["Franco Vidal", "Franco", "Franco Vidal Clips"])
def test_no_pisa_ni_se_confunde_con_uno_existente(alta, tmp_path, nombre):
    entidad = tmp_path / "contexto/entidades/franco_vidal.yaml"
    entidad.write_text("entidad: {id: franco_vidal}\n", encoding="utf-8")
    with pytest.raises(alta.AltaError, match="franco_vidal"):
        alta.crear(**{**DATOS, "nombre": nombre})
    assert _archivos(tmp_path) == ["contexto/entidades/franco_vidal.yaml"]


def test_excluido_no_se_crea(alta, tmp_path, monkeypatch):
    monkeypatch.setattr(alta.exclusion, "cargar", lambda: {"canales": [], "personas": ["Doña Ñata"]})
    with pytest.raises(alta.AltaError, match="exclusión"):
        alta.crear(**DATOS)
    assert _archivos(tmp_path) == []


def test_si_falla_a_la_mitad_no_deja_restos(alta, tmp_path, monkeypatch):
    original, veces = alta.yaml.dump, []

    def falla_al_tercero(*a, **k):
        veces.append(1)
        if len(veces) == 3:
            raise OSError("disco lleno")
        return original(*a, **k)
    monkeypatch.setattr(alta.yaml, "dump", falla_al_tercero)
    with pytest.raises(OSError):
        alta.crear(**DATOS)
    assert _archivos(tmp_path) == [] and not (tmp_path / "investigacion/dona_nata").exists()


def test_api(alta):
    from fastapi.testclient import TestClient
    from app.main import app
    api = TestClient(app)
    r = api.post("/config/clientes", json=DATOS)
    assert r.status_code == 201 and r.json()["nicho"] == "dona_nata"
    assert api.post("/config/clientes", json=DATOS).status_code == 400
    assert api.get("/config/clientes/dona_nata/alta").json()["canales"] == 0
    assert api.get("/config/clientes/nadie/alta").status_code == 404
