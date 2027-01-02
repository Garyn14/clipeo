"""test_marca.py — V3: herramientas de marca en el corte (CLIP-137, 139 y 142)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from edicion_video import agent4_video_cutter as a4, control_calidad, marca as mk

MARCA = {"id": "vacilon", "nombre": "NANDOCLIPS", "sello": "NANDO", "distintivo": "VACILÓN", "color": (255, 45, 45)}
CLAVES = ("EDICION_TITULO_MARCA", "EDICION_MARCA_AGUA", "EDICION_PLACA_FINAL")


def plan(titulo=True, marca_agua=True, placa=False):
    return {"marca": MARCA, "titulo": titulo, "marca_agua": marca_agua, "placa": placa}


@pytest.fixture
def ajustes(monkeypatch):
    """Interruptores en memoria: las pruebas no leen el .env de la máquina."""
    valores = {}
    monkeypatch.setattr(mk, "_ajuste", lambda clave, defecto: valores.get(clave, defecto))
    return valores


def _config(tmp_path, texto):
    ruta = tmp_path / "marcas.yaml"
    ruta.write_text(texto, encoding="utf-8")
    return ruta


# ── Quién tiene marca ──

def test_config_real_solo_vacilon_activa():
    assert mk.marca_del_nicho("tio_yolu") == MARCA
    assert mk.marca_del_nicho("zapatillas_peru") is None      # hasta la re-medición del 2026-12-31
    assert mk.marca_del_nicho("franco_vidal") is None
    assert mk.marca_del_nicho(None) is None


@pytest.mark.parametrize("texto", [
    "marcas: {m: {nombre: A, sello: A, distintivo: B, color: rojo}}\nnichos: {n: {marca: m, activa: true}}",
    "marcas: {}\nnichos: {n: {marca: m, activa: true}}",
    "nichos: [",
])
def test_config_rota_no_frena_el_corte(tmp_path, texto, capsys):
    assert mk.marca_del_nicho("n", _config(tmp_path, texto)) is None
    assert "sin marca" in capsys.readouterr().out


def test_varios_nichos_comparten_marca(tmp_path):
    ruta = _config(tmp_path, 'marcas: {m: {nombre: A, sello: A, distintivo: B, color: "#010203"}}\n'
                             "nichos: {x: {marca: m, activa: true}, y: {marca: m, activa: true}}")
    assert mk.marca_del_nicho("x", ruta) == mk.marca_del_nicho("y", ruta)
    assert mk.marca_del_nicho("x", ruta)["color"] == (1, 2, 3)


# ── Interruptores ──

def test_por_defecto_titulo_y_marca_de_agua_y_placa_apagada(ajustes):
    planes = [mk.plan_para("tio_yolu", f"c/{i}") for i in range(50)]
    assert all(p["titulo"] and p["marca_agua"] and not p["placa"] for p in planes)


def test_interruptor_se_relee_del_env_y_gana_el_de_legacy(tmp_path, monkeypatch):
    uno, dos = tmp_path / "a.env", tmp_path / "b.env"
    monkeypatch.setattr(mk, "_ENVS", (uno, dos))
    monkeypatch.delenv("EDICION_MARCA_AGUA", raising=False)
    assert mk._ajuste("EDICION_MARCA_AGUA", "si") == "si"
    dos.write_text("EDICION_MARCA_AGUA=No\n", encoding="utf-8")
    assert mk._ajuste("EDICION_MARCA_AGUA", "si") == "no"
    uno.write_text("EDICION_MARCA_AGUA='si'\n", encoding="utf-8")
    assert mk._ajuste("EDICION_MARCA_AGUA", "no") == "si"


def test_cada_interruptor_apaga_lo_suyo(ajustes):
    ajustes["EDICION_TITULO_MARCA"] = "no"
    assert not mk.plan_para("tio_yolu", "c")["titulo"]
    ajustes["EDICION_MARCA_AGUA"] = "no"
    assert mk.plan_para("tio_yolu", "c") is None               # nada prendido: corte de siempre


def test_placa_en_la_mitad_es_estable(ajustes):
    ajustes["EDICION_PLACA_FINAL"] = "mitad"
    con = [mk.plan_para("tio_yolu", f"c/{i}")["placa"] for i in range(200)]
    assert con == [mk.plan_para("tio_yolu", f"c/{i}")["placa"] for i in range(200)]
    assert 70 < sum(con) < 130
    ajustes["EDICION_PLACA_FINAL"] = "todos"
    assert mk.plan_para("tio_yolu", "c")["placa"]
    ajustes["EDICION_PLACA_FINAL"] = "quizás"
    assert not mk.plan_para("tio_yolu", "c")["placa"]


def test_interruptores_del_panel_coinciden_con_el_codigo():
    from app.services import env_manager
    campos = {f["key"]: f for f in env_manager.ENV_FIELDS}
    assert all(campos[c]["seccion"] == "edicion" for c in CLAVES)
    # vacío en el .env = la primera opción: tiene que ser el valor por defecto del código
    assert [campos[c]["opciones"][0]["valor"] for c in CLAVES] == ["si", "si", "no"]
    assert tuple(o["valor"] for o in campos["EDICION_PLACA_FINAL"]["opciones"]) == mk._PLACA_OPCIONES


# ── Dibujo ──

def _caja(img):
    return img.getchannel("A").point(lambda a: 255 if a > 200 else 0).getbbox()


@pytest.mark.parametrize("l1,l2", [
    ("Cuando la Tía Yolu te pregunta", "dónde estuviste el domingo 😂"),
    ("", "Corto"),
    ("Una primera línea bastante más larga de lo que el Juez suele escribir", "y una segunda que tampoco se queda corta para nada 🥹🔥"),
])
@pytest.mark.parametrize("apertura", [False, True])
def test_titulo_no_se_sale_del_cuadro(l1, l2, apertura):
    izq, arriba, der, abajo = _caja(mk.titulo(l1, l2, (255, 45, 45), apertura=apertura))
    assert izq >= 60 and der <= 1020 and arriba >= 40 and abajo <= 1400


def test_titulo_con_franja_queda_dentro_de_ella():
    _, arriba, _, abajo = _caja(mk.titulo("Le dicen «sábana vieja»", "y la razón es lo peor", (255, 45, 45), barra=656))
    assert arriba >= 40 and abajo <= 656


def test_titulo_sin_texto():
    assert mk.titulo("", "", (0, 0, 0)) is None
    assert mk.titulo("🇵🇪", "", (0, 0, 0)) is None              # solo una bandera: no queda nada que dibujar


def test_limpiar_texto():
    assert mk.limpiar("«¿Infiel yo?» 😂") == "“¿INFIEL YO?” 😂"
    assert mk.limpiar("fuego ❤️‍🔥 ya 👍🏽") == "FUEGO ❤ YA 👍"
    assert mk.limpiar("Perú 🇵🇪 ok") == "PERÚ OK"


def test_sello_en_la_esquina_y_dentro_del_video():
    for distintivo in ("VACILÓN", "CHAMBA", "X"):
        izq, arriba, der, abajo = mk.marca_agua(dict(MARCA, distintivo=distintivo)).getbbox()
        assert izq >= 780 and der <= 1000 and arriba >= 1650 and abajo <= 1850   # los directos llegan hasta x=1020
    assert mk.placa(MARCA).getbbox()


def test_emojis_de_la_fuente_del_repo():
    assert mk._emoji("🥹", 60) is not None                      # el que le falta a Windows 10
    assert mk._emoji("😂", 60).height == 60


# ── Comandos ──

def _comandos(monkeypatch, tmp_path, **k):
    comandos = []

    class Ok:
        returncode, stderr, stdout = 0, "", "1000.0"
    monkeypatch.setattr(a4.subprocess, "run", lambda cmd, **kw: comandos.append(list(map(str, cmd))) or Ok())
    a4._cut_clip(tmp_path / "v.mp4", "00:00:20", "00:01:00", "hola", "mundo", tmp_path / "c.mp4", "", False, 0,
                 source_width=640, source_height=1280, **k)
    return [c for c in comandos if c[0] == "ffmpeg"]


def _fc(cmd):
    return cmd[cmd.index("-filter_complex") + 1]


def test_sin_marca_el_comando_es_el_de_siempre(monkeypatch, tmp_path):
    cmd = _comandos(monkeypatch, tmp_path, cta_texto="Sigue")[0]
    assert cmd.count("-i") == 1 and cmd[cmd.index("-t") + 1] == "40"
    assert "overlay" not in _fc(cmd) and "drawtext" in _fc(cmd) and "0:a" in cmd


def test_titulo_todo_el_clip_apertura_y_sin_titulo(monkeypatch, tmp_path):
    info = {}
    fijo = _fc(_comandos(monkeypatch, tmp_path, marca=plan(), info=info)[0])
    assert "drawtext" not in fijo and "enable" not in fijo and info["herramientas"] == ["marca_agua", "titulo"]
    info = {}
    apertura = _fc(_comandos(monkeypatch, tmp_path, marca=plan(), estilo_texto="fijo_inicial", info=info)[0])
    assert "enable='lt(t,3.0)'" in apertura and info["herramientas"] == ["marca_agua", "titulo_apertura"]
    info = {}
    sin = _comandos(monkeypatch, tmp_path, marca=plan(), estilo_texto="sin_texto", info=info)[0]
    assert sin.count("-i") == 2 and info["herramientas"] == ["marca_agua"]


def test_solo_marca_de_agua_conserva_el_titulo_de_siempre(monkeypatch, tmp_path):
    fc = _fc(_comandos(monkeypatch, tmp_path, marca=plan(titulo=False))[0])
    assert "text='hola'" in fc and fc.count("overlay") == 1


def test_con_placa_no_hay_cta_y_se_alarga(monkeypatch, tmp_path):
    cmd = _comandos(monkeypatch, tmp_path, marca=plan(placa=True), cta_texto="Sigue")[0]
    assert "Sigue" not in _fc(cmd) and "apad=pad_dur=2.5" in _fc(cmd) and cmd[cmd.index("-t") + 1] == "42.5"
    sin = _fc(_comandos(monkeypatch, tmp_path, marca=plan(), cta_texto="Sigue")[0])
    assert "Sigue" in sin and "y=1580:" in sin                 # el llamado sube: no queda debajo del sello
    solo_titulo = _fc(_comandos(monkeypatch, tmp_path, marca=plan(marca_agua=False), cta_texto="Sigue")[0])
    assert "y=1780:" in solo_titulo


def test_si_la_marca_falla_sale_el_corte_de_siempre(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(mk, "titulo", lambda *a, **k: 1 / 0)
    info = {}
    cmd = _comandos(monkeypatch, tmp_path, marca=plan(), info=info)[0]
    assert "text='hola'" in _fc(cmd) and "herramientas" not in info
    assert "corte sin marca" in capsys.readouterr().out


def test_montaje_titulo_en_todos_y_placa_solo_al_final(monkeypatch, tmp_path):
    llamadas = []

    def cortar(video, ini, fin, l1, l2, salida, *a, **k):
        llamadas.append((l1, k["estilo_texto"], k["marca"] and k["marca"]["placa"]))
        Path(salida).write_bytes(b"x")
        return True

    class Ok:
        returncode, stderr = 0, ""
    monkeypatch.setattr(a4, "_cut_clip", cortar)
    monkeypatch.setattr(a4.subprocess, "run", lambda *a, **k: Ok())
    tramos = [{"inicio": "0:10", "fin": "0:20"}, {"inicio": "0:30", "fin": "0:40"}]
    args = (tmp_path / "v.mp4", tramos, "a", "b", tmp_path / "c.mp4", "", False, 0)
    a4._cut_compilation(*args, marca=plan(placa=True))
    assert llamadas == [("a", "fijo", False), ("a", "fijo", True)]
    llamadas.clear()
    a4._cut_compilation(*args)
    assert llamadas == [("a", "fijo", None), ("", "sin_texto", None)]


# ── Corte completo ──

def _item(**k):
    return {"publicar": True, "texto_linea1": "a", "texto_linea2": "b",
            "rango_original": {"inicio": "00:00:00", "fin": "00:00:04", "duracion_segundos": 4}, **k}


def test_la_placa_se_omite_si_pasa_de_90_s(monkeypatch, tmp_path, ajustes):
    ajustes["EDICION_PLACA_FINAL"] = "todos"
    vistos = []
    monkeypatch.setattr(a4, "_cut_clip", lambda *a, **k: vistos.append(k["marca"]["placa"]) or False)
    info = {"width": 640, "height": 1280, "has_letterbox": False, "bar_height": 0}
    for dur in (87, 88):
        item = _item(rango_original={"inicio": "0:00", "fin": f"1:{dur - 60:02d}", "duracion_segundos": dur})
        a4.cortar_item(item, tmp_path / "v.mp4", tmp_path / "c.mp4", tmp_path, nicho="tio_yolu", vid_info=info, font_rel="")
    assert vistos == [True, False]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin FFmpeg")
def test_corte_real_con_placa_y_video_mas_corto_que_lo_pedido(tmp_path, ajustes):
    """Se piden 4 s de un video de 3: la placa va tras lo que de verdad hay (hallazgo 5 del diseño)."""
    ajustes["EDICION_PLACA_FINAL"] = "todos"
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=180x320:r=15:d=3", "-f", "lavfi", "-i",
                    "sine=d=3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)],
                   check=True)
    ok, meta = a4.cortar_item(_item(), video, tmp_path / "clip.mp4", tmp_path, nicho="tio_yolu")
    assert ok and meta["estilo_titulo"] == "marca" and meta["marca"] == "vacilon"
    assert meta["herramientas"] == ["marca_agua", "placa", "titulo"]
    assert 5.2 <= control_calidad._duracion(tmp_path / "clip.mp4") <= 5.8
    assert not {"congelado", "silencio", "mudo"} & {h["codigo"] for h in meta["control_calidad"]}


# ── Edición en la revisión ──

@pytest.fixture
def sesion(tmp_path, monkeypatch):
    from app.services import review_actions as ra
    s = tmp_path / "s1"
    for d in ("clips", "chunks/chunk_001", "contenido_chunks"):
        (s / d).mkdir(parents=True)
    video = tmp_path / "directo" / "trozo_002.mp4"
    video.parent.mkdir()
    video.write_bytes(b"x")
    (s / "pipeline_estado.json").write_text(json.dumps({"url": str(video), "config": "tio_yolu"}), encoding="utf-8")
    clip = {"publicar": True, "clip_id": "clip_c001_01", "texto_linea1": "a", "texto_linea2": "b", "mood": "tension",
            "layout": "blur", "cta_texto": "Sigue", "estilo_texto": "fijo", "fuente": {"tipo": "medios", "sobre": "X"},
            "segmentos": [{"inicio": "0:10", "fin": "0:20"}, {"inicio": "0:30", "fin": "0:40"}],
            "rango_original": {"inicio": "00:00:10", "fin": "00:00:40", "duracion_segundos": 30, "momento_enfasis_seg": 8}}
    (s / "contenido_chunks" / "chunk_001.json").write_text(json.dumps({"contenido": [clip]}), encoding="utf-8")
    (s / "clips" / "clip_c001_01.json").write_text(json.dumps({"estilo_titulo": "contorno"}), encoding="utf-8")
    (s / "clips" / "clip_c001_01.mp4").write_bytes(b"x")
    llamada = {}

    def cortar(item, video_path, clip_path, carpeta, **k):
        clip_path.write_bytes(b"nuevo")
        llamada.update(item=item, video=video_path, carpeta=carpeta, **k)
        return True, {"clip": clip_path.name, "estilo_titulo": "marca", "listo_para_publicar": False}
    monkeypatch.setattr(ra, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(ra, "cortar_item", cortar)
    for nombre in ("_sacar_de_cola", "_registrar_correccion", "_guardar_evento_correccion"):
        monkeypatch.setattr(ra, nombre, lambda *a, **k: None)
    monkeypatch.setattr(ra, "_load_config", lambda canal: ({}, None))
    return ra, llamada, video


def _terminar(ra):
    """CLIP-183: la edición responde antes de cortar; aquí se espera el corte."""
    import threading
    for h in threading.enumerate():
        if h.name.startswith("recorte-"):
            h.join(60)
    vista = ra.list_clips(ra.STREAM_DATA / "s1")[0]
    assert vista["recorte"] is None, vista["recorte"]
    return vista


def test_editar_el_titulo_conserva_todo_lo_demas(sesion):
    ra, ll, video = sesion
    assert ra.edit_clip("s1", "clip_c001_01", None, "nuevo", None, None, None, "fijo_inicial")["recorte"]["estado"] == "cortando"
    vista = _terminar(ra)
    item = ll["item"]
    assert ll["video"] == video and ll["carpeta"].name == "chunk_001"          # directo: el video vive en otra carpeta
    assert ll["nicho"] == "tio_yolu" and ll["estilo_titulo"] == "contorno"
    assert (item["mood"], item["layout"], item["cta_texto"], item["fuente"]["sobre"]) == ("tension", "blur", "Sigue", "X")
    assert len(item["segmentos"]) == 2 and item["estilo_texto"] == "fijo_inicial"
    assert vista["texto_linea1"] == "nuevo" and vista["estilo_texto"] == "fijo_inicial"


def test_editar_el_tramo_deja_un_corte_simple_y_corre_el_enfasis(sesion):
    ra, ll, _ = sesion
    ra.edit_clip("s1", "clip_c001_01", None, None, None, "00:00:15", "00:00:40")
    _terminar(ra)
    assert "segmentos" not in ll["item"] and ll["item"]["rango_original"]["momento_enfasis_seg"] == 3
    assert ll["item"]["rango_original"]["duracion_segundos"] == 25 and ll["item"]["estilo_texto"] == "fijo"


def test_modo_de_titulo_invalido(sesion):
    ra, ll, _ = sesion
    with pytest.raises(ra.EdicionInvalidaError):
        ra.edit_clip("s1", "clip_c001_01", None, None, None, None, None, "gigante")
    assert not ll
