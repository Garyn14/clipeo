"""CLIP-157: medición automática a los 2 y 7 días, y razones de descarte con un clic."""

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

os.environ["PUBLICACION_MOTOR"] = os.environ["DIRECTOS_MOTOR"] = os.environ["MEDICION_MOTOR"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from investigacion import comun, medicion_auto as ma  # noqa: E402

AHORA = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
N = "nicho_x"


def _tiktok(clip, dias):
    video = int((AHORA - timedelta(days=dias)).timestamp()) << 32
    return {"session_id": "s", "clip_id": clip, "plataforma": "tiktok",
            "url": f"https://www.tiktok.com/@x/video/{video}"}


@pytest.fixture
def nicho(tmp_path, monkeypatch):
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    monkeypatch.setenv("CLIPEO_MEDICION", str(tmp_path / "medicion"))
    base = tmp_path / "pub.db"
    conn = sqlite3.connect(base)
    conn.execute("CREATE TABLE publicaciones (session_id, clip_id, plataforma, nicho, estado, publish_id, enviada_en,"
                 " prioridad_hasta)")
    conn.commit()
    conn.close()

    class Nicho:
        def __init__(self):
            self.consultas, self.enlaces = [], 0
            self.respuesta = {"vistas": 100, "likes": 1, "comentarios": 0, "edad_dias": 2.5}

        def tiktok(self, clip, dias):
            comun.registrar_publicado(N, _tiktok(clip, dias))

        def youtube(self, clip, dias):
            c = sqlite3.connect(base)
            c.execute("INSERT INTO publicaciones VALUES ('s', ?, 'youtube', ?, 'en_bandeja', ?, ?, NULL)",
                      (clip, N, f"vid_{clip}", (AHORA - timedelta(days=dias)).isoformat()))
            c.commit()
            c.close()

        def metricas(self, url):
            self.consultas.append(url)
            return self.respuesta(url) if callable(self.respuesta) else self.respuesta

        def enlazar(self, nicho, base):
            self.enlaces += 1

        def pasada(self, horas=0.0, **kw):
            return ma.pasada(N, base=base, stream_data=tmp_path, ahora=AHORA + timedelta(hours=horas),
                             **{"metricas": self.metricas, "enlazar": self.enlazar, "esperar": lambda s: None, **kw})

        def filas(self):
            return ma.leer_filas(N)

        def resumen(self):
            return ma.resumen(N, base=base, ahora=AHORA)
    return Nicho()


@pytest.mark.parametrize("edad,hito", [(None, None), (0.5, None), (1.99, None), (2.0, 2), (3.99, 2), (4.0, None),
                                       (6.9, None), (7.0, 7), (11.9, 7), (12.0, None)])
def test_ventanas(edad, hito):
    assert ma.hito_de(edad) == hito


def test_mide_solo_lo_que_toca_y_no_repite(nicho):
    for clip, dias in (("a", 1), ("b", 2.5), ("c", 5), ("d", 8), ("e", 40)):
        nicho.tiktok(clip, dias)
    nicho.youtube("f", 3)
    nicho.youtube("g", 20)
    assert nicho.pasada() == 3
    assert {(f["plataforma"], f["clave"], f["hito"]) for f in nicho.filas()} == {
        ("tiktok", "s/b", 2), ("tiktok", "s/d", 7), ("youtube", "s/f", 2)}
    assert nicho.pasada(horas=1) == 0 and len(nicho.consultas) == 3


def test_a_los_7_dias_se_mide_otra_vez(nicho):
    nicho.tiktok("a", 2.5)
    assert nicho.pasada() == 1
    nicho.respuesta = {"vistas": 900, "edad_dias": 7.5}
    assert nicho.pasada(horas=24 * 5) == 1
    assert [f["hito"] for f in nicho.filas()] == [2, 7]


def test_una_medicion_a_mano_de_esa_edad_cuenta(nicho):
    nicho.tiktok("a", 2.5)
    ma.mp.guardar(N, [{"plataforma": "tiktok", "clave": "s/a", "vistas": 50, "edad_dias": 2.2}])
    assert nicho.pasada() == 0 and nicho.consultas == []


def test_primero_lo_que_esta_por_vencer(nicho):
    nicho.tiktok("nuevo", 2.1)
    nicho.tiktok("urgente", 3.9)
    nicho.pasada()
    assert [f["clave"] for f in nicho.filas()] == ["s/urgente", "s/nuevo"]


def test_plataforma_caida_descansa_sin_frenar_a_la_otra(nicho):
    for i in range(6):
        nicho.tiktok(f"t{i}", 2.5)
    nicho.youtube("y", 2.2)
    nicho.respuesta = lambda url: None if "tiktok" in url else {"vistas": 5, "edad_dias": 2.2}
    assert nicho.pasada() == 1
    assert sum("tiktok" in u for u in nicho.consultas) == ma.FALLOS_SEGUIDOS
    assert "TikTok no respondió" in nicho.resumen()["avisos"][0]
    nicho.pasada(horas=1)
    assert sum("tiktok" in u for u in nicho.consultas) == ma.FALLOS_SEGUIDOS      # descansa
    nicho.respuesta = {"vistas": 7, "edad_dias": 2.7}
    assert nicho.pasada(horas=5) == 6                                            # se recupera sola
    assert nicho.resumen()["avisos"] == []


def test_un_video_borrado_no_se_consulta_para_siempre(nicho):
    nicho.tiktok("borrado", 7.1)
    nicho.respuesta = None
    for h in range(0, 24 * 4):
        nicho.pasada(horas=h)
    assert len(nicho.consultas) == ma.MAX_INTENTOS


def test_sin_edad_usa_la_calculada(nicho):
    nicho.youtube("a", 2.5)
    nicho.respuesta = {"vistas": 3, "edad_dias": None}
    nicho.pasada()
    assert nicho.filas()[0]["edad_dias"] == 2.5


def test_un_error_de_red_no_rompe_la_pasada(nicho):
    nicho.tiktok("a", 2.5)

    def cae(url):
        raise TimeoutError
    nicho.respuesta = cae
    assert nicho.pasada() == 0 and nicho.filas() == []


def test_enlaza_cada_12_horas_y_un_fallo_no_frena_la_medicion(nicho):
    nicho.tiktok("a", 2.5)

    def falla(n, b):
        raise RuntimeError("sin red")
    assert nicho.pasada(enlazar=falla) == 1
    assert "videos nuevos en TikTok" in nicho.resumen()["avisos"][0]
    nicho.pasada(horas=1)
    assert nicho.enlaces == 0
    nicho.pasada(horas=5)        # tras un fallo no espera las 12 h
    nicho.pasada(horas=10)
    assert nicho.enlaces == 1
    nicho.pasada(horas=18)
    assert nicho.enlaces == 2 and nicho.resumen()["avisos"] == []


def test_se_corta_al_cerrar_el_panel_y_guarda_lo_medido(nicho):
    nicho.tiktok("a", 2.5)
    nicho.tiktok("b", 2.6)
    assert nicho.pasada(esperar=lambda s: True) == 1 and len(nicho.filas()) == 1


def test_tope_por_pasada(nicho, monkeypatch):
    monkeypatch.setattr(ma, "MAX_POR_PASADA", 2)
    for i in range(3):
        nicho.tiktok(f"c{i}", 2.5)
    assert nicho.pasada() == 2 and nicho.resumen()["pendientes"] == 1 and nicho.pasada(horas=1) == 1


def test_resumen_sin_nada_y_linea_a_medio_escribir(nicho):
    assert nicho.resumen() == {"revisado": None, "ultima_medicion": None, "pendientes": 0, "avisos": [],
                               "medidos": {"2": 0, "7": 0}}
    nicho.tiktok("a", 2.5)
    nicho.pasada()
    with (comun.carpeta_nicho(N) / "metricas_publicados.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"plataforma": "tik')
    assert nicho.resumen()["medidos"] == {"2": 1, "7": 0}


# ── Razones de descarte ─────────────────────────────────────

def test_el_juez_lee_la_razon_y_las_antiguas_siguen_igual(nicho):
    for titulo, extra in (("viejo", {"razon": "es venta"}), ("ab", {"motivo": "aburrido", "razon": None}),
                          ("rep", {"motivo": "repetido", "razon": "salió el lunes"}), ("ot", {"motivo": "otro", "razon": None})):
        comun.registrar_correccion(N, {"accion": "descartado", "juez": {"tipo": "t", "fuerza": 5, "linea1": titulo}, **extra})
    assert comun.cargar_correcciones(N).splitlines() == [
        "- DESCARTÓ «viejo» (tipo t, fuerza 5): es venta",
        "- DESCARTÓ «ab» (tipo t, fuerza 5): aburrido, no engancha",
        "- DESCARTÓ «rep» (tipo t, fuerza 5): repetido de otro clip (el momento en sí no es malo). salió el lunes",
        "- DESCARTÓ «ot» (tipo t, fuerza 5)",
    ]


@pytest.fixture
def cliente(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.routers import clips
    llamadas = []
    monkeypatch.setattr(clips.review_actions, "discard_clip", lambda *a: llamadas.append(a))
    app = FastAPI()
    app.include_router(clips.router)
    c = TestClient(app)
    c.llamadas, c.ruta = llamadas, clips.router.prefix.replace("{session_id}", "s") + "/c1/discard"
    return c


def test_api_descarte_con_motivo(cliente):
    assert cliente.post(cliente.ruta, json={"motivo": "aburrido"}).status_code == 200
    assert cliente.post(cliente.ruta, json={"razon": "x"}).status_code == 200
    assert cliente.post(cliente.ruta, json={"motivo": "inventado"}).status_code == 422
    assert cliente.llamadas == [("s", "c1", None, None, "aburrido"), ("s", "c1", None, "x", None)]


def test_descartar_guarda_el_motivo(tmp_path, nicho, monkeypatch):
    from app.services import review_actions as ra
    sesion = tmp_path / "s1"
    sesion.mkdir()
    (sesion / "pipeline_estado.json").write_text(json.dumps({"config": N}), encoding="utf-8")
    chunk = sesion / "chunk_001.json"
    chunk.write_text(json.dumps({"contenido": [{"texto_linea1": "T", "juez": {"tipo": "t", "fuerza": 4}}]}), encoding="utf-8")
    monkeypatch.setattr(ra, "_resolve", lambda s, c: (sesion, {"chunk_file": chunk, "pos": 0, "clip_id": c}))
    for f in ("_sacar_de_cola", "_borrar_archivos_clip", "limpiar_restos_descartados", "regenerate_contenido_final"):
        monkeypatch.setattr(ra, f, lambda *a, **k: None)
    eventos = []
    monkeypatch.setattr(ra, "_guardar_evento_descarte", lambda *a: eventos.append(a))
    ra.discard_clip("s1", "c1", None, None, "mal_titulo")
    fila = json.loads((comun.carpeta_nicho(N) / "correcciones.jsonl").read_text(encoding="utf-8"))
    assert (fila["accion"], fila["motivo"], fila["razon"]) == ("descartado", "mal_titulo", None)
    assert eventos == [] and json.loads(chunk.read_text(encoding="utf-8"))["contenido"][0]["revision_descartado"]
