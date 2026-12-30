"""CLIP-166: un título nombra a alguien solo con prueba, y corregir el nombre corrige también las descripciones."""

from pathlib import Path

import pytest
import yaml

from agentes import personas as p

NICHO = Path(__file__).resolve().parents[1] / "contexto" / "nichos" / "tio_yolu.yaml"
PERSONAS = yaml.safe_load(NICHO.read_text(encoding="utf-8"))["personas"]
TIO = "directo_tio_yolu_tioyolula1_20261227_114336_c002"


def ver(l1, l2="", personas=()):
    return {"linea1": l1, "linea2": l2, "personas": [{"nombre": n, "prueba": f, "rol": r} for n, f, r in personas]}


@pytest.mark.parametrize("sesion, de", [
    (TIO, "Tío Yolu"),
    ("directo_tio_yolu_elmatiwasi1_20261209_230854", "Matiwasi"),
    ("directo_tio_yolu_tiayolu_20261209_230854_c001", "Tía Yolu"),
    ("directo_tio_yolu_yordy.picn_20261227_161338_c001", None),   # cuenta sin dueño declarado: no se supone
    ("20261118_medios_JkZGahVz3RQ", "Tío Yolu"),                  # no es un directo: el principal del cliente
])
def test_de_quien_es_el_video(sesion, de):
    assert p.duena(PERSONAS, sesion) == de


def test_el_juez_sabe_de_que_cuenta_es_el_directo():
    assert "@tioyolula1: es de Tío Yolu" in p.bloque_contexto(PERSONAS, TIO, "tio_yolu")
    assert "distintas personas" in p.bloque_contexto(PERSONAS, "directo_tio_yolu_yordy.picn_20261227_161338", "tio_yolu")
    assert p.bloque_contexto(PERSONAS, "20261118_medios_x") == "" == p.bloque_contexto([], TIO)
    assert p.bloque_prompt([]) == ""


def test_caso_michelin_sin_prueba_sale_con_el_rol():
    v = ver("Tío Yolu presiona a Jorgito", "por el precio de los Michelin 😂",
            [("Tío Yolu", "", "el jefe"), ("Jorgito", "", "su trabajador")])
    r = p.comprobar(v, PERSONAS, "Tío Yolu", "cuánto cuesta los michelin dime el precio")
    assert (r["linea1"], r["linea2"]) == ("Tío Yolu presiona a su trabajador", "por el precio de los Michelin 😂")
    assert r["personas"]["titulo_con_nombre"].startswith("Tío Yolu presiona a Jorgito")
    assert {d["nombre"]: d["confirmado"] for d in r["personas"]["detalle"]} == {"Tío Yolu": True, "Jorgito": False}


def test_con_la_frase_en_el_video_el_nombre_se_queda():
    v = ver("Le dicen que la tienda es filtro", "y Jorgito inventa el aire 😂",
            [("Jorgito", "Me entristece ver mi tienda así feo, Jorge", "su camarógrafo")])
    r = p.comprobar(v, PERSONAS, "Tío Yolu", "Oye, me entristece ver mi tienda así feo, Jorge. ¿A qué hora llegará?")
    assert r["linea2"].startswith("y Jorgito") and r["personas"]["detalle"][0]["confirmado"]


@pytest.mark.parametrize("frase, cerca", [
    ("Jorgito, ven para acá", "aquí nadie dice eso"),     # frase inventada
    ("dime el precio", "dime el precio de esa"),          # existe, pero no dice su nombre
])
def test_una_prueba_falsa_no_vale(frase, cerca):
    r = p.comprobar(ver("Jorgito responde", "", [("Jorgito", frase, "su trabajador")]), PERSONAS, None, cerca)
    assert r["linea1"] == "Su trabajador responde"


@pytest.mark.parametrize("frase", ["hola tía Yolu", "ese tío Fritz"])
def test_nombrar_a_otro_no_prueba_a_tio_yolu(frase):
    r = p.comprobar(ver("Tío Yolu canta", "", [("Tío Yolu", frase, "el jefe")]), PERSONAS, None, frase)
    assert r["linea1"] == "El jefe canta"


def test_el_trato_tambien_prueba():
    v = ver("Tío Yolu elogia a la clienta", "", [("Tío Yolu", "[05:16] De Jaén, tío", "el jefe")])
    assert p.comprobar(v, PERSONAS, None, "¿De dónde? De Jaén, tío. Ah ya")["linea1"].startswith("Tío Yolu")


@pytest.mark.parametrize("rol", ["", "Jorgito el trabajador", "un señor que estaba por ahí"])
def test_sin_un_rol_util_va_el_del_nicho_o_se_avisa(rol):
    v = ver("Jorgito responde", "", [("Jorgito", "", rol)])
    assert p.comprobar(v, PERSONAS, None, "")["linea1"] == "Su trabajador responde"   # el papel del nicho
    r = p.comprobar(v, [{"nombre": "Jorgito"}], None, "")
    assert r["linea1"] == "Jorgito responde"
    assert not r["personas"]["detalle"][0]["confirmado"] and "titulo_con_nombre" not in r["personas"]


@pytest.mark.parametrize("contexto, cerca, queda", [
    ("Mi hijo es libre de mirar", "No, mi hijo es libre de mirar, señor", "Tía Yolu responde"),
    ("Mi hijo es libre de mirar", "aquí se habla de otra cosa", "La jefa responde"),   # frase inventada
    ("", "mi hijo es libre", "La jefa responde"),
])
def test_deducir_por_el_contexto(contexto, cerca, queda):
    v = ver("Tía Yolu responde", "", [("Tía Yolu", "", "la jefa")])
    v["personas"][0]["contexto"] = contexto
    r = p.comprobar(v, PERSONAS, None, cerca)
    assert r["linea1"] == queda and not r["personas"]["detalle"][0]["confirmado"]


def test_tio_y_tia_yolu_en_el_mismo_titulo():
    """Caso real (@somos.la.1, 29/12): salió «La Tía el jefe llega y amenaza al jefe»."""
    v = ver("La Tía Yolu llega y amenaza", "al Tío Yolu con cachapucarlo 😂", [("Tío Yolu", "", "el jefe")])
    r = p.comprobar(v, PERSONAS, None, "ahí viene la tía Yolu", "ahí viene la tía Yolu")
    assert (r["linea1"], r["linea2"]) == ("La Tía Yolu llega y amenaza", "al jefe con cachapucarlo 😂")
    assert p.sin_nombrar(r["personas"]) == ["Tío Yolu"]
    c = {"publicacion": {"tiktok": {"descripcion": "La Tía Yolu reta al Tío Yolu. Yolu huye"}}}
    p.corregir_textos(c, "La Tía Yolu amenaza al Tío Yolu hoy", "La Tía Yolu amenaza a un cliente hoy", PERSONAS)
    assert c["publicacion"]["tiktok"]["descripcion"] == "La Tía Yolu reta a un cliente. Un cliente huye"


def test_un_contexto_que_dice_el_nombre_es_prueba():
    v = ver("Matiwasi resume su año", "", [("Matiwasi", "", "el chico")])
    v["personas"][0]["contexto"] = "Matías, ¿qué siente?"
    assert p.comprobar(v, PERSONAS, None, "Matías, ¿qué siente? Duro")["personas"]["detalle"][0]["confirmado"]


def test_si_lo_nombran_en_el_clip_se_queda_con_aviso():
    v = ver("Matiwasi se lanza a cantar", "", [("Matiwasi", "", "el chico")])
    r = p.comprobar(v, PERSONAS, None, "cambia de paso, Matiwasi", "cambia de paso, Matiwasi")
    assert r["linea1"].startswith("Matiwasi")
    assert r["personas"]["detalle"] == [{"nombre": "Matiwasi", "confirmado": False, "prueba": "se dice en el clip"}]


def test_nicho_sin_personas_no_cambia_nada():
    assert p.comprobar(ver("Jorgito responde", "x"), [], None, "") == {"linea1": "Jorgito responde", "linea2": "x", "personas": None}


def clip():
    return {"hashtags": ["#tioyolu", "#jorgito"], "publicacion": {
        "tiktok": {"descripcion": "El Tío Yolu presiona a Jorgito. Jorgito no sabe el precio.", "hashtags": ["#jorgito", "#fyp"]},
        "youtube_shorts": {"titulo_alt": "La cara de Jorgito 😂", "descripcion": "", "hashtags": [], "tags_backend": ["jorgito", "tío yolu"]}}}


def test_corregir_el_titulo_corrige_todo_lo_demas():
    c = clip()
    assert p.corregir_textos(c, "Tío Yolu presiona a Jorgito por el precio", "Tío Yolu presiona a su trabajador por el precio", PERSONAS) == []
    assert c["publicacion"]["tiktok"] == {"descripcion": "El Tío Yolu presiona a su trabajador. Su trabajador no sabe el precio.", "hashtags": ["#fyp"]}
    assert c["publicacion"]["youtube_shorts"]["titulo_alt"] == "La cara de su trabajador 😂"
    assert c["publicacion"]["youtube_shorts"]["tags_backend"] == ["tío yolu"] and c["hashtags"] == ["#tioyolu"]


def test_si_reescribe_el_titulo_se_avisa_en_vez_de_adivinar():
    c = clip()
    assert p.corregir_textos(c, "Tío Yolu presiona a Jorgito", "¿Cuánto cuestan los Michelin?", PERSONAS) == ["Tío Yolu", "Jorgito"]
    assert "Jorgito" in c["publicacion"]["tiktok"]["descripcion"]


@pytest.mark.parametrize("antes, despues, texto, queda", [
    ("presiona a Jorgito hoy", "presiona al vendedor hoy", "La cara de Jorgito", "La cara del vendedor"),
    ("la broma del Tío Yolu hoy", "la broma de su vendedor hoy", "Reacción del Tío Yolu", "Reacción de su vendedor"),
    ("canta Jorgito hoy", "canta Matiwasi hoy", "Jorgito canta con @jorgito", "Matiwasi canta con @jorgito"),
])
def test_contracciones_y_cuentas(antes, despues, texto, queda):
    c = {"publicacion": {"tiktok": {"descripcion": texto}}}
    p.corregir_textos(c, antes, despues, PERSONAS)
    assert c["publicacion"]["tiktok"]["descripcion"] == queda
