"""
test_imagen_abajo.py — CLIP-144: foto del producto abajo, elegida por el operador en Revisión → Editar.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from edicion_video import agent4_video_cutter as a4
from edicion_video import imagen_abajo as ia
from edicion_video import marca as mk

RECORTE = {"x": 0.4, "y": 0.2, "ancho": 0.3}
FIJA = {"t": 2.0, "recorte": RECORTE, "desde": None, "hasta": None}


def momento(desde, hasta, t=2.0):
    return {"t": t, "recorte": RECORTE, "desde": desde, "hasta": hasta}


# ── Datos ──

def test_validar_limpia_y_acepta_vacio():
    assert ia.validar(None) == [] and ia.validar([]) == []
    assert ia.validar([dict(FIJA, sobra="x")], 10) == [FIJA]


@pytest.mark.parametrize("mala", [
    dict(FIJA, t=99.0), dict(FIJA, t=-1), dict(FIJA, t=float("nan")), dict(FIJA, t="2"),
    dict(FIJA, recorte={"x": 0.4, "y": 0.2, "ancho": 0.01}), dict(FIJA, recorte={"x": 1.2, "y": 0.2, "ancho": 0.3}),
    dict(FIJA, recorte=None), momento(5.0, None), momento(5.0, 5.2), momento(8.0, 5.0),
])
def test_validar_rechaza(mala):
    with pytest.raises(ia.ImagenInvalidaError):
        ia.validar([mala], 10)


def test_validar_tope_de_fotos():
    with pytest.raises(ia.ImagenInvalidaError):
        ia.validar([FIJA] * (ia.MAX_FOTOS + 1))


def test_ventanas_en_segundos_del_corte():
    corta, fuera, larga = momento(105.0, 110.0), momento(10.0, 20.0), momento(90.0, 999.0)
    assert ia.ventanas([corta, fuera], 100, 30) == [(corta, 5.0, 10.0)]
    assert ia.ventanas([larga], 100, 30) == [(larga, 0.0, 30.0)]
    assert ia.ventanas([momento(129.8, 140.0)], 100, 30) == []          # un parpadeo no se pone
    # la fija va primero: la de momento queda encima
    assert [v[0] for v in ia.ventanas([corta, FIJA], 100, 30)] == [FIJA, corta]


def test_caja_siempre_dentro_y_con_la_proporcion_del_panel():
    for r in (RECORTE, {"x": 0.95, "y": 0.9, "ancho": 0.3}, {"x": 0, "y": 0, "ancho": 1}):
        x, y, w, h = ia.caja(r, 1920, 1080)
        assert x >= 0 and y >= 0 and x + w <= 1920 and y + h <= 1080 and w % 2 == h % 2 == 0
        assert abs(w / h - ia.PROPORCION) < 0.01


# ── Título de siempre (cuentas sin marca activa) ──

def _vf(costura, estilo_texto="fijo", estilo_titulo="caja"):
    return a4._build_vf("Hola", "mundo", "", True, 400, estilo_texto, layout="blur", encuadre_filtro="null",
                        estilo_titulo=estilo_titulo, costura=costura)[0]


def test_el_titulo_sin_marca_baja_a_la_costura_mientras_hay_foto():
    vf = _vf("between(t,5,10)")
    assert vf.count("text='Hola'") == 2
    assert vf.count("enable='not(between(t,5,10))'") == 3 and vf.count("enable='(between(t,5,10))'") == 3


def test_titulo_solo_al_inicio_con_foto():
    vf = _vf("between(t,5,10)", "fijo_inicial")
    assert ":enable=lte" not in vf and vf.count("enable='lte(t,") == 6


def test_sin_foto_el_filtro_no_cambia():
    assert "enable" not in _vf(None) and _vf(None).count("text='Hola'") == 1


# ── cortar_item ──

HORIZONTAL = {"width": 1920, "height": 1080, "has_letterbox": True, "bar_height": 656}
VERTICAL = {"width": 640, "height": 1280, "has_letterbox": False, "bar_height": 0}


def _item(**k):
    return {"publicar": True, "texto_linea1": "a", "texto_linea2": "b", "layout": "blur",
            "rango_original": {"inicio": "00:00:00", "fin": "00:00:08", "duracion_segundos": 8}, **k}


@pytest.fixture
def sin_ffmpeg(monkeypatch):
    from edicion_video import control_calidad
    llamadas = []

    def cortar(*a, **k):
        llamadas.append(k)
        Path(a[5]).write_bytes(b"x")
        if k.get("fotos"):
            k["info"]["imagen_abajo"] = True
        return True
    monkeypatch.setattr(a4, "_cut_clip", cortar)
    monkeypatch.setattr(control_calidad, "revisar", lambda *a, **k: [])
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: defecto)
    return llamadas


def _cortar(tmp_path, item, info=HORIZONTAL):
    return a4.cortar_item(item, tmp_path / "v.mp4", tmp_path / "c.mp4", tmp_path, nicho="x", vid_info=info, font_rel="")


def test_sin_foto_el_corte_es_el_de_siempre(tmp_path, sin_ffmpeg):
    ok, meta = _cortar(tmp_path, _item())
    assert ok and len(sin_ffmpeg) == 1 and "fotos" not in sin_ffmpeg[0]
    assert "imagen_abajo" not in meta and meta["control_calidad"] == []


def test_con_foto_queda_anotado_el_modo(tmp_path, sin_ffmpeg):
    assert _cortar(tmp_path, _item(imagenes=[FIJA]))[1]["imagen_abajo"] == {"fotos": 1, "modo": "todo"}
    _, meta = _cortar(tmp_path, _item(imagenes=[momento(1.0, 4.0), momento(5.0, 7.0)]))
    assert meta["imagen_abajo"] == {"fotos": 2, "modo": "momento"} and meta["control_calidad"] == []


def test_vertical_o_apagada_sale_sin_foto_y_avisa(tmp_path, sin_ffmpeg, monkeypatch):
    _, meta = _cortar(tmp_path, _item(imagenes=[FIJA]), VERTICAL)
    assert "horizontal" in meta["control_calidad"][0]["detalle"]
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: "no" if clave == "EDICION_IMAGEN_ABAJO" else defecto)
    _, meta = _cortar(tmp_path, _item(imagenes=[FIJA]))
    assert "apagada" in meta["control_calidad"][0]["detalle"]
    assert all("fotos" not in k for k in sin_ffmpeg)


@pytest.mark.parametrize("falla", ["false", "excepcion"])
def test_si_la_foto_falla_el_clip_sale_normal(tmp_path, sin_ffmpeg, monkeypatch, falla):
    normal = a4._cut_clip

    def cortar(*a, **k):
        if k.get("fotos"):
            k["info"]["imagen_abajo"] = True
            if falla == "excepcion":
                raise RuntimeError("sin cuadro")
            return False
        return normal(*a, **k)
    monkeypatch.setattr(a4, "_cut_clip", cortar)
    ok, meta = _cortar(tmp_path, _item(imagenes=[FIJA]))
    assert ok and "imagen_abajo" not in meta
    assert meta["control_calidad"][0]["codigo"] == "imagen_abajo" and "falló" in meta["control_calidad"][0]["detalle"]


def test_un_montaje_recibe_las_fotos_en_cada_parte(tmp_path, sin_ffmpeg):
    segmentos = [{"inicio": "0:00", "fin": "0:03"}, {"inicio": "0:05", "fin": "0:08"}]
    a4._cut_compilation(tmp_path / "v.mp4", segmentos, "a", "b", tmp_path / "c.mp4", "", True, 400,
                        imagenes=[FIJA], info={})
    assert [k["fotos"][0] for k in sin_ffmpeg] == [[FIJA], [FIJA]]


# ── Corte real ──

@pytest.fixture(scope="module")
def video(tmp_path_factory):
    """8 s de video 640×360: azul, con un cuadro rojo a la derecha solo entre los segundos 2 y 3."""
    ruta = tmp_path_factory.mktemp("v") / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=640x360:r=15:d=8", "-f", "lavfi",
                    "-i", "sine=d=8", "-vf", "drawbox=x=400:y=100:w=200:h=180:color=red:t=fill:enable='between(t,2,3)'",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "15", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(ruta)], check=True)
    return ruta


def _color(clip, t, x, y):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(clip), "-frames:v", "1", "-vf",
                        f"crop=2:2:{x}:{y},format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True)
    rojo, _, azul = r.stdout[:3]
    return "rojo" if rojo > 150 and azul < 100 else "azul" if azul > 150 and rojo < 100 else (rojo, azul)


ROJA = {"x": 0.68, "y": 0.36, "ancho": 0.2}      # dentro del cuadro rojo


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
@pytest.mark.parametrize("nicho", ["tio_yolu", "sin_marca"])
def test_corte_real_la_foto_entra_y_sale_en_su_momento(tmp_path, video, monkeypatch, nicho):
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: "no" if clave == "EDICION_PLACA_FINAL" else defecto)
    clip = tmp_path / "c.mp4"
    foto = {"t": 2.5, "recorte": ROJA, "desde": 4.0, "hasta": 6.0}
    ok, meta = a4.cortar_item(_item(imagenes=[foto]), video, clip, tmp_path, nicho=nicho)
    assert ok and meta["imagen_abajo"] == {"fotos": 1, "modo": "momento"}
    assert [_color(clip, t, 540, 1400) for t in (3.6, 4.5, 5.5, 6.5)] == ["azul", "rojo", "rojo", "azul"]
    assert _color(clip, 5, 60, 300) == "azul"                     # arriba sigue el video


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
def test_corte_real_foto_todo_el_clip(tmp_path, video, monkeypatch):
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: "no" if clave == "EDICION_PLACA_FINAL" else defecto)
    clip = tmp_path / "c.mp4"
    ok, meta = a4.cortar_item(_item(imagenes=[{"t": 2.5, "recorte": ROJA, "desde": None, "hasta": None}]), video, clip,
                              tmp_path, nicho="tio_yolu")
    assert ok and meta["imagen_abajo"]["modo"] == "todo"
    assert [_color(clip, t, 540, 1400) for t in (0.1, 4, 7.7)] == ["rojo"] * 3


# ── Edición en la revisión y API ──

@pytest.fixture
def sesion(tmp_path, monkeypatch, video):
    from app.services import review_actions as ra
    s = tmp_path / "s1"
    for d in ("clips", "contenido_chunks"):
        (s / d).mkdir(parents=True)
    (s / "pipeline_estado.json").write_text(json.dumps({"url": str(video), "config": "x"}), encoding="utf-8")
    (s / "contenido_chunks" / "chunk_001.json").write_text(
        json.dumps({"contenido": [_item(clip_id="clip_c001_01")]}), encoding="utf-8")
    (s / "clips" / "clip_c001_01.mp4").write_bytes(b"x")
    monkeypatch.setattr(ra, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(ra, "cortar_item", lambda item, v, c, d, **k: (bool(c.write_bytes(b"n")), {"clip": c.name}))
    for nombre in ("_sacar_de_cola", "_registrar_correccion", "_guardar_evento_correccion"):
        monkeypatch.setattr(ra, nombre, lambda *a, **k: None)
    monkeypatch.setattr(ra, "_load_config", lambda canal: ({}, None))
    return ra


def _terminar(ra):
    """CLIP-183: la edición responde antes de cortar; aquí se espera el corte."""
    import threading
    for h in threading.enumerate():
        if h.name.startswith("recorte-"):
            h.join(60)
    vista = ra.list_clips(ra.STREAM_DATA / "s1")[0]
    assert vista["recorte"] is None, vista["recorte"]
    return vista


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
def test_editar_guarda_conserva_y_quita_las_fotos(sesion):
    def editar(**k):
        sesion.edit_clip("s1", "clip_c001_01", None, None, None, None, None, **k)
        return _terminar(sesion)["imagenes"]
    assert editar(imagenes=[FIJA]) == [FIJA]
    assert editar() == [FIJA]                      # editar otra cosa no las toca
    assert editar(imagenes=[]) == []
    with pytest.raises(sesion.EdicionInvalidaError):
        editar(imagenes=[dict(FIJA, t=99.0)])      # el video dura 8 s


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
def test_api_del_editor(sesion):
    from fastapi.testclient import TestClient

    from app.main import app
    api = TestClient(app)      # sin "with": no arranca los motores de fondo
    base = "/sessions/s1/clips/clip_c001_01"
    info = api.get(f"{base}/imagen").json()
    assert info["disponible"] and (info["ancho"], info["alto"]) == (640, 360) and len(info["tramos"]) == 1
    r = api.get(f"{base}/cuadro?t=2.5")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"
    assert api.get(f"{base}/cuadro?t=500").status_code == 500
    assert abs(api.get(f"{base}/cuadro-nitido?t=2.5&x=0.6&y=0.2&ancho=0.3").json()["t"] - 2.5) <= 1.1
    assert api.post(f"{base}/edit", json={"imagenes": [dict(FIJA, desde=3)]}).status_code == 422
    assert api.post(f"{base}/edit", json={"imagenes": [FIJA]}).json()["recorte"]["estado"] == "cortando"
    assert _terminar(sesion)["imagenes"] == [FIJA]
    assert api.get("/sessions/s1/clips/nada/imagen").status_code == 404


def test_interruptor_en_el_panel():
    from app.services import env_manager
    campo = {f["key"]: f for f in env_manager.ENV_FIELDS}["EDICION_IMAGEN_ABAJO"]
    assert campo["seccion"] == "edicion" and campo["opciones"][0]["valor"] == "si"
