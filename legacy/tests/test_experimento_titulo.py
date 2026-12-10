"""test_experimento_titulo.py — CLIP-44: variantes de título y su comparación con la audiencia."""

import json

from edicion_video import agent4_video_cutter as a4


def test_asignacion_estable_y_mitad_y_mitad(monkeypatch):
    monkeypatch.delenv("EXPERIMENTO_TITULO", raising=False)
    claves = [f"s/clip_c001_{i:02d}" for i in range(200)]
    variantes = [a4.estilo_titulo_para(c) for c in claves]
    assert variantes == [a4.estilo_titulo_para(c) for c in claves]          # estable
    assert 70 < variantes.count("contorno") < 130                            # ~mitad


def test_se_puede_apagar_o_fijar(monkeypatch):
    monkeypatch.setenv("EXPERIMENTO_TITULO", "0")
    assert a4.estilo_titulo_para("x") == "caja"
    monkeypatch.setenv("EXPERIMENTO_TITULO", "contorno")
    assert a4.estilo_titulo_para("x") == "contorno"


def test_contorno_quita_la_caja_y_agrega_borde_pero_no_toca_el_cta():
    vf, params = a4._build_vf("Atacan a balazos", "tienda del tío Fritz", "", True, 420, "fijo",
                              cta_texto="Sigue para más", duracion_clip=30, estilo_titulo="contorno")
    assert "color=white:t=fill" not in vf and "borderw=5:bordercolor=black" in vf
    assert "box=1:boxcolor=white" in vf                                       # el CTA conserva su caja
    assert params["estilo_titulo"] == "contorno"
    vf_caja, _ = a4._build_vf("Atacan a balazos", "tienda del tío Fritz", "", True, 420, "fijo")
    assert "color=white:t=fill" in vf_caja and "borderw=5" not in vf_caja


def test_comparar_agrupa_outliers_por_variante(tmp_path):
    from evaluacion.experimento_titulo import comparar
    for clip, estilo in (("c1", "caja"), ("c2", "contorno"), ("c3", "contorno")):
        d = tmp_path / "s1" / "clips"; d.mkdir(parents=True, exist_ok=True)
        (d / f"{clip}.json").write_text(json.dumps({"estilo_titulo": estilo}), encoding="utf-8")
    etiquetas = [{"clave_correccion": "s1/c1", "outlier": 2.0}, {"clave_correccion": "s1/c2", "outlier": 5.0},
                 {"clave_correccion": "s1/c3", "outlier": 0.5}, {"clave_correccion": "s1/nada", "outlier": 9.0}]
    assert comparar(etiquetas, tmp_path) == {"caja": [2.0], "contorno": [5.0, 0.5]}


def test_la_memoria_del_nicho_fija_el_estilo(monkeypatch, tmp_path):
    """CLIP-119: `estilo_titulo` en referencias.yaml gana al experimento; EXPERIMENTO_TITULO fijo gana a la memoria."""
    from investigacion import comun
    (tmp_path / "fritz").mkdir()
    (tmp_path / "fritz" / "referencias.yaml").write_text("estilo_titulo: contorno\n", encoding="utf-8")
    (tmp_path / "otro").mkdir()
    (tmp_path / "otro" / "referencias.yaml").write_text("estilo_titulo: rarisimo\n", encoding="utf-8")
    monkeypatch.setattr(comun, "carpeta_nicho", lambda nicho: tmp_path / nicho)
    monkeypatch.delenv("EXPERIMENTO_TITULO", raising=False)
    claves = [f"s/clip_c001_{i:02d}" for i in range(40)]
    assert {a4.estilo_titulo_para(c, "fritz") for c in claves} == {"contorno"}
    assert {a4.estilo_titulo_para(c, "otro") for c in claves} == {"caja", "contorno"}     # valor inválido: experimento
    assert {a4.estilo_titulo_para(c, "sin_memoria") for c in claves} == {"caja", "contorno"}
    monkeypatch.setenv("EXPERIMENTO_TITULO", "caja")
    assert a4.estilo_titulo_para("x", "fritz") == "caja"


def test_nicho_de_sesion_lee_el_estado_hacia_arriba(tmp_path):
    chunk = tmp_path / "sesion" / "chunks" / "c001"
    chunk.mkdir(parents=True)
    assert a4.nicho_de_sesion(chunk) is None
    (tmp_path / "sesion" / "pipeline_estado.json").write_text(json.dumps({"config": "zapatillas_peru"}), encoding="utf-8")
    assert a4.nicho_de_sesion(chunk) == "zapatillas_peru"


def test_memoria_real_de_fritz_fija_contorno_y_trae_los_tipos_nuevos():
    import yaml
    from investigacion import comun
    d = yaml.safe_load(comun.ruta_memoria("zapatillas_peru").read_text(encoding="utf-8"))
    assert d["estilo_titulo"] == "contorno"
    tipos = {t["tipo"]: t for t in d["tipos_que_funcionan"]}
    assert tipos["regateo_y_picardia"]["estado"] == "experimento"
    assert tipos["medios_y_polemica"]["estado"] == "experimento"
    assert tipos["producto_y_precio"]["estado"] == "principal"
