"""
test_partida.py — CLIP-138: pantalla partida para fuentes horizontales (plan y filtro, sin OpenCV ni video).
"""

import re

import pytest

from edicion_video import marca as mk
from edicion_video import partida

ANCHO, ALTO = 1920, 1080
PASO = 0.5
PLANTILLA = {"arriba_x": [-0.345, 0.29], "abajo_x": [0.31, 1.0]}


def cara(cx, cy=430, w=110):
    return (cx - w // 2, cy - w // 2, w, w)


def muestras(caras_por_muestra):
    return [(round(i * PASO, 2), list(c)) for i, c in enumerate(caras_por_muestra)]


DOS = [cara(700), cara(1500)]
UNA = [cara(960, w=300)]


def test_etiqueta_dos_personas_una_y_archivo():
    m = muestras([DOS, UNA, [], DOS])
    rec = [None, None, None, (600, 100, 900, 700)]
    assert partida.etiquetar(m, rec, ANCHO, ALTO) == ["dos", "una", "una", "archivo"]


def test_afiches_y_gente_al_fondo_no_cuentan_como_dos():
    afiche = cara(1500, cy=150)                       # cara en la parte alta (foto en la pared)
    chiquita = cara(1500, w=30)                       # gente al fondo
    distinta = [cara(700, w=300), cara(1500, w=90)]   # primer plano con alguien chico detrás
    m = muestras([[cara(700), afiche], [cara(700), chiquita], distinta])
    assert partida.etiquetar(m, None, ANCHO, ALTO) == ["una", "una", "una"]


def test_tramos_pegan_parpadeos_y_cubren_todo_el_clip():
    t = [i * PASO for i in range(12)]
    e = ["dos"] * 5 + ["una"] + ["dos"] * 2 + ["una"] * 4   # un parpadeo de 0,5 s en medio
    assert partida.tramos(t, e, 6.0) == [[0.0, 4.0, "dos"], [4.0, 6.0, "una"]]


def test_bordes_van_al_cambio_de_toma_cercano():
    t = [i * PASO for i in range(12)]
    e = ["dos"] * 6 + ["una"] * 6
    assert partida.tramos(t, e, 6.0, cortes=[2.6]) == [[0.0, 2.6, "dos"], [2.6, 6.0, "una"]]
    assert partida.tramos(t, e, 6.0, cortes=[0.5]) == [[0.0, 3.0, "dos"], [3.0, 6.0, "una"]]   # muy lejos


def test_sin_suficiente_partida_no_se_parte():
    m = muestras([UNA] * 16 + [DOS] * 4)
    assert partida.planear(m, None, None, ANCHO, ALTO, 10.0) is None


def test_fuente_vertical_no_se_parte():
    assert partida.planear(muestras([DOS] * 10), None, None, 1080, 1920, 5.0) is None


def test_plan_dos_pone_arriba_a_la_del_centro_y_recortes_validos():
    m = muestras([[cara(900), cara(1600)]] * 10)
    plan = partida.planear(m, None, None, ANCHO, ALTO, 5.0)
    assert [t.tipo for t in plan] == ["dos"]
    arriba, abajo = plan[0].arriba, plan[0].abajo
    assert arriba[0] < 900 < arriba[0] + arriba[2] and abajo[0] < 1600 < abajo[0] + abajo[2]
    for x, y, w, h in (arriba, abajo):
        assert x >= 0 and y >= 0 and x + w <= ANCHO and y + h <= ALTO
        assert w % 2 == 0 and h % 2 == 0
        assert w / h == pytest.approx(partida.PROPORCION, rel=0.02)


def test_plan_archivo_usa_la_plantilla():
    m = muestras([[]] * 10)
    rec = [(600, 120, 1200, 760)] * 10
    plan = partida.planear(m, rec, PLANTILLA, ANCHO, ALTO, 5.0)
    assert [t.tipo for t in plan] == ["archivo"]
    arriba, abajo = plan[0].arriba, plan[0].abajo
    assert arriba[0] + arriba[2] <= 600 + 0.29 * 1200 + 2        # conductores: a la izquierda
    assert abajo[0] >= 600 + 0.31 * 1200 - 2                      # archivo: a la derecha
    sin_plantilla = partida.planear(m, rec, None, ANCHO, ALTO, 5.0)
    assert sin_plantilla is None                                  # sin plantilla del canal, el archivo no se usa


def test_filtro_superpone_los_paneles_solo_en_los_tramos_partidos():
    m = muestras([[cara(900), cara(1600)]] * 8 + [UNA] * 4)
    plan = partida.planear(m, None, None, ANCHO, ALTO, 6.0)
    f = partida.filtro(plan, "scale=1080:1920")
    assert f.startswith("split=2[_pt][_pp0];[_pt]scale=1080:1920[_pc0]")
    assert "vstack=2" in f and f"pad=1080:{partida.PANEL_ALTO + partida.FRANJA}" in f
    assert re.search(r"overlay=0:0:enable='between\(t,0\.000,3\.999\)'$", f)
    assert partida.cuando(plan) == "between(t,0.000,3.999)"


def test_mas_de_tres_geometrias_vuelven_al_encuadre():
    plan = [partida.Tramo(i, i + 1, "dos", (100 * i, 0, 400, 354), (1200, 0, 400, 354)) for i in range(5)]
    f = partida.filtro(plan, "null")
    assert f.count("vstack=2") == partida.MAX_GRUPOS
    assert [t.tipo for t in plan].count("una") == 2


def test_plantilla_del_canal(tmp_path):
    cfg = tmp_path / "p.yaml"
    cfg.write_text("plantillas:\n  podcast:\n    canales: ['Fritz Sport']\n    color_hsv: [[0,0,0],[1,1,1]]\n",
                   encoding="utf-8")
    assert partida.plantilla_del_canal("FRITZ SPORT oficial", cfg)["nombre"] == "podcast"
    assert partida.plantilla_del_canal("Otro canal", cfg) is None
    assert partida.plantilla_del_canal(None, cfg) is None


def test_plantilla_real_del_repo_es_valida():
    p = partida.plantilla_del_canal("Fritz Sport")
    assert p and len(p["color_hsv"]) == 2 and len(p["arriba_x"]) == 2 and len(p["abajo_x"]) == 2


def test_recorte_fijo_respaldo():
    m = muestras([[cara(1400)], [], [cara(1420)]])
    [(t, x)] = partida.recorte_fijo(m, ANCHO, ALTO)
    assert t == 0.0 and 0 <= x <= ANCHO - 864 and x < 1400 < x + 864
    assert partida.recorte_fijo(muestras([[], []]), ANCHO, ALTO) is None


def test_interruptor_apaga(monkeypatch):
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: "no" if clave == "EDICION_PANTALLA_PARTIDA" else defecto)
    assert partida.activado() is False
    assert partida.partir("x.mp4", 0, 10, ANCHO, ALTO) is None


# ── Título de marca en la costura ──

MARCA = {"id": "chamba", "nombre": "NANDOCLIPS", "sello": "NANDO", "distintivo": "CHAMBA", "color": (255, 214, 0)}
PLAN = {"marca": MARCA, "titulo": True, "marca_agua": False, "placa": False}


def test_titulo_centrado_en_la_costura():
    img = mk.titulo("Línea chica", "LÍNEA GRANDE", MARCA["color"], centro=partida.COSTURA_Y)
    arriba, abajo = img.getbbox()[1], img.getbbox()[3]
    assert arriba < partida.COSTURA_Y < abajo
    assert abs((arriba + abajo) / 2 - partida.COSTURA_Y) < 40


def test_tramo_con_partida_pone_dos_titulos_alternados(tmp_path):
    filtro, entradas, hechas = mk.tramo("null", PLAN, "uno", "dos", "fijo", 10.0, tmp_path, 1,
                                        partida="between(t,0,4)")
    assert len(entradas) == 2 and hechas == ["titulo"]
    assert "enable='not(between(t,0,4))'" in filtro and "enable='(between(t,0,4))'" in filtro


def test_tramo_con_partida_y_apertura(tmp_path):
    filtro, _, _ = mk.tramo("null", PLAN, "uno", "dos", "fijo_inicial", 10.0, tmp_path, 1, apertura_s=3.0,
                            partida="between(t,0,4)")
    assert "enable='lt(t,3.0)*not(between(t,0,4))'" in filtro
    assert "enable='lt(t,3.0)*(between(t,0,4))'" in filtro


def test_tramo_sin_partida_no_cambia(tmp_path):
    filtro, entradas, _ = mk.tramo("null", PLAN, "uno", "dos", "fijo", 10.0, tmp_path, 1)
    assert len(entradas) == 1 and "enable" not in filtro


def test_interruptor_en_el_panel():
    from app.services import env_manager
    campo = {f["key"]: f for f in env_manager.ENV_FIELDS}["EDICION_PANTALLA_PARTIDA"]
    # vacío en el .env = la primera opción: tiene que ser el valor por defecto del código ("si")
    assert campo["seccion"] == "edicion" and campo["opciones"][0]["valor"] == "si"
