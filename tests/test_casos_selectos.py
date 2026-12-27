"""CLIP-158 — casos de evaluación desde lo publicado: qué descartes cuentan, resultados claros y datos ocultos."""

import re

import pytest

from evaluacion import casos as casos_mod
from evaluacion import evaluar, exportar_casos as ex


@pytest.mark.parametrize("registro, esperado", [
    ({"motivo": "aburrido"}, True),
    ({"motivo": "sin_contexto", "razon": "título raro"}, True),
    ({"motivo": "repetido"}, False),
    ({"motivo": "mal_cortado"}, False),
    ({"motivo": "otro", "razon": "no real"}, True),
    ({"motivo": "otro"}, None),
    ({"razon": "No clipeable"}, True),
    ({"razon": "Repetido de otra sesión no culpa del clip"}, False),
    ({"razon": "duplicado"}, False),
    ({"razon": "Pudo tener más picardia el título"}, False),
    ({"razon": "Error al identificar personas"}, False),
    ({}, None),
])
def test_descarte_del_momento(registro, esperado):
    assert ex.descarte_del_momento(registro) is esperado


def _fila(clave, vistas, edad=7.2, plataforma="tiktok"):
    return {"clave": clave, "vistas": vistas, "edad_dias": edad, "plataforma": plataforma, "titulo": "t",
            "url": f"https://www.tiktok.com/@x/video/{clave[-1]}00"}


def test_resultados_claros():
    filas = [_fila("S/1", 10000), _fila("S/2", 1000), _fila("S/3", 1000), _fila("S/4", 400), _fila("S/5", 90),
             _fila("S/6", 90000, plataforma="youtube"), _fila("S/7", 90000, edad=2.1), _fila("S/1", 30000, edad=20)]
    r = ex.resultados_claros(filas)
    assert [(e["clave_correccion"], e["outlier"]) for e in r] == [("S/1", 10.0), ("S/4", 0.4)]   # 5 no se repartió
    assert r[0]["video_id"] == "100"
    assert ex.resultados_claros([]) == []


def _caso(n, publicar=True):
    return {"id": f"c{n}", "clave_correccion": f"S/{n}", "esperado": {"publicar": publicar}}


def test_seleccionar_reparte_los_aprobados():
    casos = [_caso(n) for n in range(10)] + [_caso(10, False), _caso(11, False)]
    r = [c["id"] for c in ex.seleccionar(casos, {"S/0"}, {"S/11"}, 3)]
    assert r == ["c0", "c1", "c4", "c7", "c10"]
    assert len(ex.seleccionar(casos, set(), set(), 99)) == 12


def test_ocultar_datos():
    caso = {"id": "a", "clave_correccion": "live_987654321/clip", "video_id": "987654321",
            "transcripcion": "Juan Pérez: llama al 9-8-7 654 321, juan pérez. a@b.com. Juanita sigue",
            "hablantes": {"S0": {"nombre": "Matiwasi (Nombre Completo)"}, "S1": {"nombre": None}}}
    r = ex.ocultar_datos(caso, {"Juan Pérez": "[nombre]", "Juan": "[otro]"})
    assert r["transcripcion"] == "[nombre]: llama al [teléfono], [nombre]. [correo]. Juanita sigue"
    assert r["hablantes"]["S0"]["nombre"] == "Matiwasi"
    assert r["clave_correccion"] == caso["clave_correccion"] and r["video_id"] == "987654321"
    assert "Juan Pérez" in caso["transcripcion"]      # no toca el original


def test_no_exporta_sin_la_lista_local(tmp_path, capsys):
    assert ex.main(["tio_yolu", "--selectos", "2", "--ocultar", str(tmp_path / "no.yaml")]) == 1
    assert "repo público" in capsys.readouterr().out


def test_casos_de_yolu_del_repo():
    casos = casos_mod.cargar_nicho("tio_yolu")
    buenos = sum(c["esperado"]["publicar"] for c in casos)
    assert len(casos) >= 30 and 0.35 < buenos / len(casos) < 0.65
    assert sum(c["evidencia"].startswith("audiencia") for c in casos) >= 15
    for c in casos:
        assert not ex._TELEFONO.search(c["transcripcion"]), c["id"]
        for info in (c.get("hablantes") or {}).values():
            assert "(" not in (info.get("nombre") or ""), c["id"]


def test_evaluar_todos_en_orden(monkeypatch):
    monkeypatch.setattr(evaluar, "evaluar_caso", lambda c, direccion=False: c["id"])
    assert evaluar.evaluar_todos([_caso(1), _caso(2)]) == ["c1", "c2"]
