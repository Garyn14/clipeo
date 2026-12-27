"""CLIP-159 — ejemplos propios con resultado real para el juez, y evaluación sin que vea la respuesta."""

import yaml

from evaluacion import casos as casos_mod
from evaluacion import evaluar


def _prompt(tmp_path, nicho, excluir):
    from agentes import juez
    from investigacion import comun

    evaluar._preparar_memoria(tmp_path, nicho, excluir)
    antes, comun.RAIZ = comun.RAIZ, tmp_path
    try:
        return juez.system_prompt(nicho)
    finally:
        comun.RAIZ = antes


def test_el_juez_de_yolu_ve_los_ejemplos_y_el_de_fritz_no():
    from agentes import juez

    yolu = juez.system_prompt("tio_yolu")
    assert "RESULTADOS REALES DE ESTA CUENTA" in yolu
    assert "- NO RINDIÓ 0.1x (698 vistas) «Tío Yolu presume 25 mil pares de zapatillas por piso»: solo una cifra" in yolu
    assert "RESULTADOS REALES DE ESTA CUENTA" not in juez.system_prompt("zapatillas_peru")


def test_al_evaluar_un_caso_no_ve_su_resultado(tmp_path):
    pistas = yaml.safe_load((casos_mod.DIR_CASOS / "tio_yolu.pistas.yaml").read_text(encoding="utf-8"))
    completo = " ".join(_prompt(tmp_path / "todo", "tio_yolu", None).split())
    for n, (clave, textos) in enumerate(pistas.items()):
        prompt = " ".join(_prompt(tmp_path / str(n), "tio_yolu", clave).split())
        for t in textos:
            assert " ".join(t.split()) in completo and " ".join(t.split()) not in prompt, t


def test_un_ejemplo_se_quita_al_evaluarlo(tmp_path):
    from investigacion import comun

    datos = yaml.safe_load((comun.carpeta_nicho("tio_yolu") / "ejemplos_propios.yaml").read_text(encoding="utf-8"))
    claves = {c["clave_correccion"] for c in casos_mod.cargar_nicho("tio_yolu")}
    for n, e in enumerate(datos["rindieron"] + datos["no_rindieron"]):
        assert e["clip"] in claves
        prompt = _prompt(tmp_path / str(n), "tio_yolu", e["clip"])
        assert e["titulo"] not in prompt and "RESULTADOS REALES" in prompt
