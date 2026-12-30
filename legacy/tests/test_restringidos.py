"""test_restringidos.py — CLIP-169: los clips que TikTok frena no cuentan al medir qué tipos rinden."""

import json
import sys

import pytest

from investigacion import aprendizaje, comun, restringidos

URL = "https://www.tiktok.com/@cuenta/video/"


def _fila(clave, vistas, tipo, plataforma="tiktok", video=None):
    return {"plataforma": plataforma, "clave": clave, "url": URL + (video or clave), "medido": "2026-12-20",
            "vistas": vistas, "edad_dias": 7, "tipo": tipo}


def _csv(tmp_path, texto):
    ruta = tmp_path / "revision.csv"
    ruta.write_text(texto, encoding="utf-8-sig")
    return ruta


def test_id_de_video_ignora_parametros():
    assert restringidos.id_video(URL + "123?lang=es") == "123"
    assert restringidos.id_video("https://www.youtube.com/shorts/AAA") is None
    assert restringidos.id_video(None) is None


def test_el_frenado_no_cuenta_en_su_tipo_ni_en_la_mediana():
    filas = [_fila("1", 1000, "x"), _fila("2", 10, "x"), _fila("3", 500, "y")]
    cuentan, frenados, sin_revisar = aprendizaje.separar_frenados(filas, {"1": False, "2": True})
    assert ([f["clave"] for f in cuentan], frenados, sin_revisar) == (["1", "3"], 1, 1)
    tabla = {r["tipo"]: (r["n"], r["mediana_outlier"]) for r in aprendizaje.por_tipo(aprendizaje.con_outlier(cuentan))}
    assert tabla == {"x": (1, 1.33), "y": (1, 0.67)}


def test_otras_plataformas_no_cambian():
    filas = [_fila("1", 10, "x", plataforma="youtube")]
    assert aprendizaje.separar_frenados(filas, {"1": True}) == (filas, 0, 0)


def test_sin_lista_cuentan_todos():
    filas = [_fila("1", 1000, "x"), _fila("2", 10, "x")]
    assert aprendizaje.separar_frenados(filas, {}) == (filas, 0, 2)


def test_importa_solo_la_cuenta_y_un_clip_liberado_vuelve_a_contar(tmp_path, monkeypatch):
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    assert restringidos.cargar("n") == {}
    ruta = _csv(tmp_path, f"cuenta,url,restringido,motivo\nA,{URL}1,si,no original\nA,{URL}2,no,\nB,{URL}3,si,x\n")
    restringidos.importar("n", restringidos.leer_csv(ruta, "2026-12-30", "a"))
    assert restringidos.cargar("n") == {"1": True, "2": False}
    # Una revisión más vieja importada después no pisa a la reciente; una más nueva sí
    vieja = _csv(tmp_path, f"url,restringido\n{URL}2,sí\n")
    restringidos.importar("n", restringidos.leer_csv(vieja, "2026-12-01"))
    nueva = _csv(tmp_path, f"url,restringido\n{URL}1,no\n")
    restringidos.importar("n", restringidos.leer_csv(nueva, "2027-01-05"))
    assert restringidos.cargar("n") == {"1": False, "2": False}


@pytest.mark.parametrize("fila", [f"{URL}1,", f"{URL}1,quizas", "https://ejemplo.com/x,si"])
def test_un_valor_dudoso_detiene_la_importacion(tmp_path, fila):
    with pytest.raises(ValueError, match="línea 2"):
        restringidos.leer_csv(_csv(tmp_path, f"url,restringido\n{fila}\n"), "2026-12-30")


def test_el_reporte_avisa_lo_que_deja_fuera(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    d = comun.carpeta_nicho("n"); d.mkdir(parents=True)
    filas = [_fila("1", 1000, "x"), _fila("2", 10, "x"), _fila("3", 500, "y")]
    (d / "metricas_publicados.jsonl").write_text("\n".join(json.dumps(f) for f in filas), encoding="utf-8")
    restringidos.importar("n", [{"revisado": "2026-12-30", "video": "2", "restringido": True, "motivo": None}])
    monkeypatch.setattr(sys, "argv", ["aprendizaje", "n"])
    monkeypatch.setattr(sys.stdout, "reconfigure", lambda **k: None, raising=False)
    aprendizaje.main()
    salida = capsys.readouterr().out
    assert "1 clips frenados" in salida and "2 sin revisar" in salida
