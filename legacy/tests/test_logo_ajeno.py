"""CLIP-145: el logo de otra app se difumina en el corte, solo si está y sin costar nunca un clip."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from edicion_video import agent4_video_cutter as a4
from edicion_video import control_calidad, imagen_abajo
from edicion_video import logo_ajeno as la
from edicion_video import marca as mk

LOGO = {"logo": "prism", "parecido": 0.95, "escala": 1.0, "caja": [0.768, 0.904, 0.208, 0.058]}
HORIZONTAL = {"width": 1920, "height": 1080, "has_letterbox": True, "bar_height": 656}
FFMPEG = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")


def _item(**k):
    return {"texto_linea1": "Hola", "texto_linea2": "mundo", "estilo_texto": "fijo", "layout": "blur",
            "rango_original": {"inicio": "00:00:01", "fin": "00:00:05", "duracion_segundos": 4}, **k}


# ── Filtro ──

def test_cada_logo_tiene_su_plantilla():
    assert {p.stem for p in la.CARPETA.glob("*.png")} == set(la.LOGOS)


@FFMPEG
@pytest.mark.parametrize("ancho,alto,caja", [
    (1920, 1080, LOGO["caja"]),
    (1280, 720, LOGO["caja"]),
    (854, 480, LOGO["caja"]),
    (480, 834, [0.3, 0.4, 0.5, 0.05]),
    (1920, 1080, [0.0, 0.0, 0.2, 0.05]),       # pegado a una esquina
    (1920, 1080, [0.8, 0.95, 0.2, 0.05]),      # pegado a la otra
])
def test_el_filtro_es_valido_en_cualquier_medida_y_posicion(ancho, alto, caja):
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={ancho}x{alto}:r=10:d=0.5", "-vf",
                        la.filtro(dict(LOGO, caja=caja), ancho, alto), "-f", "null", "-"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ── Decisión ──

@pytest.fixture
def decision(monkeypatch):
    """plan() sin leer video: se controla qué se encontró y qué se ve antes y después de difuminar."""
    pytest.importorskip("cv2")
    estado = {"logo": LOGO, "antes": 0.9, "despues": 0.1, "ajuste": "si"}
    monkeypatch.setattr(la, "buscar", lambda *a, **k: estado["logo"])
    monkeypatch.setattr(la, "presente", lambda *a, previo="", **k: estado["despues" if previo else "antes"])
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: estado["ajuste"])
    return estado


def _plan():
    return la.plan("v.mp4", [(1.0, 5.0)], 60.0, 1920, 1080)


def test_con_logo_se_difumina_sin_aviso(decision):
    f, aviso = _plan()
    assert "gblur" in f and aviso is None


def test_sin_logo_o_apagado_no_toca_nada(decision):
    decision["logo"] = None
    assert _plan() == (None, None)
    decision.update(logo=LOGO, antes=0.2)      # el directo lo tiene, pero no en este clip
    assert _plan() == (None, None)
    decision.update(antes=0.9, ajuste="no")
    assert _plan() == (None, None)


def test_con_duda_no_lo_toca_y_avisa(decision):
    decision["logo"] = dict(LOGO, parecido=0.6)
    f, aviso = _plan()
    assert f is None and "PRISM Live" in aviso


def test_si_todavia_se_nota_avisa(decision):
    decision["despues"] = 0.8
    f, aviso = _plan()
    assert f and "notarse" in aviso


def test_un_error_al_buscar_no_rompe_el_corte(decision, monkeypatch):
    monkeypatch.setattr(la, "buscar", lambda *a, **k: 1 / 0)
    f, aviso = _plan()
    assert f is None and "no se pudo comprobar" in aviso


# ── Corte ──

@pytest.fixture
def corte(tmp_path, monkeypatch):
    """cortar_item sin FFmpeg: anota con qué se llamó a cada corte. `falla` hace fallar los que llevan el filtro."""
    estado = {"llamadas": [], "falla": False}

    def cortar(*a, **k):
        estado["llamadas"].append(k)
        Path(a[5]).write_bytes(b"x")
        return not (estado["falla"] and k.get("logo_filtro"))
    monkeypatch.setattr(a4, "_cut_clip", cortar)
    monkeypatch.setattr(a4, "_duracion_video", lambda v: 60.0)
    monkeypatch.setattr(control_calidad, "revisar", lambda *a, **k: [])
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: defecto)
    monkeypatch.setattr(la, "plan", lambda *a, **k: ("FILTRO", None))
    (tmp_path / "v.mp4").write_bytes(b"x")

    def _cortar(item):
        return a4.cortar_item(item, tmp_path / "v.mp4", tmp_path / "c.mp4", tmp_path, nicho="x", vid_info=HORIZONTAL,
                              font_rel="")
    estado["cortar"] = _cortar
    return estado


def test_el_corte_lleva_el_filtro_y_queda_anotado(corte):
    ok, meta = corte["cortar"](_item())
    assert ok and meta["logo_difuminado"] is True and meta["control_calidad"] == []
    assert [k["logo_filtro"] for k in corte["llamadas"]] == ["FILTRO"]


def test_sin_logo_el_corte_es_el_de_siempre(corte, monkeypatch):
    monkeypatch.setattr(la, "plan", lambda *a, **k: (None, None))
    ok, meta = corte["cortar"](_item())
    assert ok and "logo_difuminado" not in meta and "logo_filtro" not in corte["llamadas"][0]


def test_un_montaje_lo_lleva_en_cada_parte(corte, monkeypatch):
    partes = [{"inicio": "0:01", "fin": "0:03"}, {"inicio": "0:05", "fin": "0:08"}]
    vistos = []
    monkeypatch.setattr(la, "plan", lambda v, tramos, *a, **k: vistos.append(tramos) or ("FILTRO", None))
    unir = subprocess.CompletedProcess([], 0, "", "")
    monkeypatch.setattr(a4.subprocess, "run", lambda cmd, **k: Path(cmd[-1]).write_bytes(b"x") and unir)
    ok, meta = corte["cortar"](_item(segmentos=partes))
    assert ok and meta["logo_difuminado"] and vistos == [[(1.0, 3.0), (5.0, 8.0)]]
    assert [k["logo_filtro"] for k in corte["llamadas"]] == ["FILTRO"] * 2


def test_si_el_difuminado_falla_el_clip_sale_igual_y_avisa(corte):
    corte["falla"] = True
    ok, meta = corte["cortar"](_item())
    assert ok and "logo_difuminado" not in meta
    assert [h["codigo"] for h in meta["control_calidad"]] == ["logo_ajeno"]


def test_el_interruptor_esta_en_configuracion():
    from app.services import env_manager
    campo = {f["key"]: f for f in env_manager.ENV_FIELDS}["EDICION_LOGO_AJENO"]
    assert [o["valor"] for o in campo["opciones"]] == ["si", "no"] and campo["seccion"] == "edicion"


# ── Con video de verdad ──

@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    """Dos videos iguales de 12 s con movimiento, uno con el logo de PRISM puesto como lo pone la app."""
    pytest.importorskip("cv2")
    if not shutil.which("ffmpeg"):
        pytest.skip("sin FFmpeg")
    d = tmp_path_factory.mktemp("logo")
    fondo = "testsrc2=s=1280x720:r=10:d=12,rotate=a=t:c=gray,eq=brightness=-0.15:contrast=0.6"
    salida = ["-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
    con, sin = d / "con_logo.mp4", d / "sin_logo.mp4"      # "con.mp4" no: CON es un nombre reservado de Windows
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", fondo, "-f", "lavfi", "-i", "sine=d=12",
                    *salida, str(sin)], check=True, stdin=subprocess.DEVNULL, timeout=60)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(sin), "-i", str(la.CARPETA / "prism.png"),
                    "-filter_complex",
                    "[1:v]format=gray,scale=iw*2/3:-2,split[a][b];[a]geq=lum=255[c];[c][b]alphamerge[l];"
                    "[0:v][l]overlay=983:650[v]", "-map", "[v]", "-map", "0:a", *salida, str(con)],
                   check=True, stdin=subprocess.DEVNULL, timeout=60)
    return con, sin


def test_encuentra_el_logo_una_sola_vez_por_video(videos, tmp_path, monkeypatch):
    con, sin = videos
    r = la.buscar(con, 12.0, 1280, 720, tmp_path)
    assert r["logo"] == "prism" and r["parecido"] >= la.SEGURO
    assert abs(r["caja"][0] * 1280 - 983) < 4 and abs(r["caja"][1] * 720 - 650) < 4
    assert la.buscar(sin, 12.0, 1280, 720, tmp_path) is None
    assert set(json.loads((tmp_path / "logo_ajeno.json").read_text(encoding="utf-8"))) == {"con_logo.mp4", "sin_logo.mp4"}
    monkeypatch.setattr(la, "_quieto", lambda *a, **k: pytest.fail("volvió a leer el video"))
    assert la.buscar(con, 12.0, 1280, 720, tmp_path) == r


@pytest.mark.parametrize("con_foto", [False, True])
def test_corte_real_sin_rastro_del_logo(videos, tmp_path, monkeypatch, con_foto):
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: defecto)
    comandos, correr = [], subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda cmd, *a, **k: comandos.append(cmd) or correr(cmd, *a, **k))
    fotos = {"imagenes": [{"t": 2.0, "recorte": {"x": 0.6, "y": 0.6, "ancho": 0.3}, "desde": 2.0, "hasta": 4.0}]}
    clip = tmp_path / "c.mp4"
    ok, meta = a4.cortar_item(_item(**(fotos if con_foto else {})), videos[0], clip, tmp_path, nicho="x")
    assert ok and meta["logo_difuminado"] and bool(meta.get("imagen_abajo")) == con_foto
    assert not [h for h in meta["control_calidad"] if h["codigo"] in ("logo_ajeno", "imagen_abajo")]
    if con_foto:   # la foto también sale del cuadro ya difuminado
        assert any("delogo" in " ".join(c) and any(str(x).endswith("foto_0.png") for x in c) for c in comandos)


def test_corte_real_sin_logo_es_identico(videos, tmp_path, monkeypatch):
    salidas = []
    for ajuste in ("si", "no"):
        monkeypatch.setattr(mk, "_ajuste",
                            lambda clave, defecto, a=ajuste: a if clave == "EDICION_LOGO_AJENO" else defecto)
        clip = tmp_path / f"{ajuste}.mp4"
        ok, meta = a4.cortar_item(_item(), videos[1], clip, tmp_path, nicho="x", estilo_titulo="caja")
        assert ok and "logo_difuminado" not in meta
        salidas.append(subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-map", "0:v", "-f", "md5", "-"],
                                      capture_output=True, text=True).stdout)
    assert salidas[0] and salidas[0] == salidas[1]


def test_el_previo_va_antes_del_recorte_de_la_foto(monkeypatch, tmp_path):
    visto = {}

    def correr(cmd, **k):
        visto["vf"] = cmd[cmd.index("-vf") + 1]
        (tmp_path / "f.png").write_bytes(b"x")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(imagen_abajo.subprocess, "run", correr)
    imagen_abajo.extraer("v.mp4", 1.0, tmp_path / "f.png", (0, 0, 10, 10), previo="PREVIO")
    assert visto["vf"].startswith("PREVIO,crop=")
