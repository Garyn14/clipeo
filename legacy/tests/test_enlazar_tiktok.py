"""test_enlazar_tiktok.py — CLIP-69: enlace automático de videos de TikTok con sus clips (sin red ni ffprobe)."""

import json
import random
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from investigacion import comun, enlazar_tiktok as et

T0 = datetime(2026, 11, 19, 20, 0, tzinfo=timezone.utc)


def _video(i, dur, minutos):
    return {"id": f"V{i}", "url": f"https://www.tiktok.com/@x/video/V{i}", "duracion": dur,
            "publicado": T0 + timedelta(minutes=minutos)}


def _borrador(clip, dur, minutos, sid="S1"):
    return {"session_id": sid, "clip_id": clip, "duracion": dur, "enviada": T0 + timedelta(minutes=minutos)}


def test_emparejar_por_duracion_y_orden():
    videos = [_video(1, 66.0, 30), _video(2, 20.4, 90), _video(3, 35.0, 60), _video(4, 50.0, 100)]
    pend = [_borrador("c3", 66.0, 0), _borrador("c5", 20.0, 80), _borrador("c2", 35.0, 0),
            _borrador("c2b", 35.0, -600, sid="S0"), _borrador("c9", 50.0, 120)]
    enlaces, ambiguos = et.emparejar(videos, pend)
    assert {(v["id"], b["clip_id"]) for v, b in enlaces} == {("V1", "c3"), ("V2", "c5")}
    assert len(ambiguos) == 1 and ambiguos[0]["video"]["id"] == "V3"          # dos borradores de 35 s: no adivina
    # V4 no se enlaza: su borrador se envió DESPUÉS de publicado


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    comun.carpeta_nicho("n").mkdir(parents=True)
    monkeypatch.setattr(et, "perfil", lambda nicho: "@x")
    base = tmp_path / "pub.db"
    conn = sqlite3.connect(base)
    conn.execute("CREATE TABLE publicaciones (plataforma, nicho, estado, session_id, clip_id, enviada_en, ruta_video)")
    conn.executemany("INSERT INTO publicaciones VALUES ('tiktok','n','en_bandeja',?,?,?,?)", [
        ("S1", "c3", (T0).isoformat(), "c3.mp4"), ("S1", "c5", (T0 + timedelta(minutes=80)).isoformat(), "c5.mp4")])
    conn.commit(); conn.close()
    duraciones = {"c3.mp4": 66.0, "c5.mp4": 20.0}
    return base, (lambda ruta: duraciones.get(ruta))


def test_enlazar_registra_sin_duplicar(entorno):
    base, dur = entorno
    lector = lambda h: [_video(1, 66.0, 30), _video(2, 20.0, 90)]
    r = et.enlazar("n", lector=lector, base=base, duracion=dur)
    assert [e["clip_id"] for e in r["enlazados"]] == ["c3", "c5"] and r["error"] is None
    filas = [json.loads(l) for l in (comun.carpeta_nicho("n") / "publicados.jsonl").read_text(encoding="utf-8").splitlines()]
    assert filas[0]["video_id"] == "V1" and filas[0]["origen"] == "automatico"
    assert et.enlazar("n", lector=lector, base=base, duracion=dur)["enlazados"] == []     # segunda vez: nada nuevo


def test_no_pisa_link_pegado_a_mano_y_simular(entorno):
    base, dur = entorno
    comun.registrar_publicado("n", {"session_id": "S1", "clip_id": "c3", "plataforma": "tiktok",
                                    "video_id": "MANUAL", "url": "https://www.tiktok.com/@x/video/MANUAL"})
    lector = lambda h: [_video(1, 66.0, 30), _video(2, 20.0, 90)]
    r = et.enlazar("n", simular=True, lector=lector, base=base, duracion=dur)
    assert [e["clip_id"] for e in r["enlazados"]] == ["c5"]                               # c3 ya tenía link a mano
    assert len((comun.carpeta_nicho("n") / "publicados.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_perfil_caido_no_rompe(entorno):
    base, dur = entorno

    def lector(h):
        raise RuntimeError("captcha")
    r = et.enlazar("n", lector=lector, base=base, duracion=dur)
    assert "no se pudo leer" in r["error"] and r["enlazados"] == []


# ── CLIP-151: reconocer el clip por su imagen ──

def _img(semilla):
    return et._normalizar(random.Random(semilla).randbytes(et.ANCHO_IMG * et.ALTO_IMG))


def _elegir(portadas, clips):
    return et.comparador(portada=portadas.get, cuadros=lambda ruta: clips[ruta])


def _dos_borradores():
    return [dict(_borrador("c1", 35.0, 0), ruta="1.mp4"), dict(_borrador("c2", 35.0, 5), ruta="2.mp4")]


def test_varios_borradores_se_deciden_por_imagen():
    a, b = _img(3), _img(8)
    video = dict(_video(1, 35.0, 60), portada="p1")
    enlaces, ambiguos = et.emparejar([video], _dos_borradores(), _elegir({"p1": b}, {"1.mp4": [a], "2.mp4": [a, b]}))
    assert [(v["id"], x["clip_id"]) for v, x in enlaces] == [("V1", "c2")] and not ambiguos


@pytest.mark.parametrize("portada,clips", [
    (_img(21), {"1.mp4": [_img(3)], "2.mp4": [_img(8)]}),     # la portada no es de ninguno
    (_img(3), {"1.mp4": [_img(3)], "2.mp4": [_img(3)]}),      # dos clips que arrancan igual
    (None, {"1.mp4": [_img(3)], "2.mp4": [_img(8)]}),         # no se pudo leer la portada
    (_img(3), {"1.mp4": [], "2.mp4": []}),                    # clips ilegibles
])
def test_imagen_no_concluyente_no_adivina(portada, clips):
    video = dict(_video(1, 35.0, 60), portada="p1")
    enlaces, ambiguos = et.emparejar([video], _dos_borradores(), _elegir({"p1": portada}, clips))
    assert not enlaces and len(ambiguos) == 1


def test_lo_resuelto_por_imagen_libera_al_resto():
    """V1 (sin portada) tenía dos candidatos; al reconocer V2 por imagen le queda uno solo."""
    a, b = _img(3), _img(8)
    videos = [_video(1, 35.0, 60), dict(_video(2, 35.0, 90), portada="p2")]
    enlaces, ambiguos = et.emparejar(videos, _dos_borradores(), _elegir({"p2": b}, {"1.mp4": [a], "2.mp4": [b]}))
    assert {(v["id"], x["clip_id"]) for v, x in enlaces} == {("V1", "c1"), ("V2", "c2")} and not ambiguos


def test_portada_y_cuadros_reales_coinciden(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("sin ffmpeg")
    video, foto = tmp_path / "c.mp4", tmp_path / "p.png"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=270x480:d=1:r=10", "-pix_fmt", "yuv420p",
                    str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-frames:v", "1", str(foto)], check=True)
    portada = et.imagen_portada(foto.as_uri())
    assert max(sum(x * y for x, y in zip(portada, c)) for c in et.imagenes_clip(video)) > et.PARECIDO_MIN
