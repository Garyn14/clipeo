"""CLIP-183: editar un clip responde enseguida, no pisa otros cambios y, si el corte falla, deja el clip como estaba."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services import recortes  # noqa: E402
from app.services import review_actions as ra  # noqa: E402

S, A, B, C = "s1", "clip_c001_01", "clip_c001_02", "clip_c001_03"


@pytest.fixture
def sesion(tmp_path, monkeypatch):
    """Tres clips del mismo trozo; cada corte espera a que la prueba lo suelte."""
    s = tmp_path / S
    for d in ("clips", "contenido_chunks"):
        (s / d).mkdir(parents=True)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    (s / "pipeline_estado.json").write_text(json.dumps({"url": str(video), "config": "x"}), encoding="utf-8")
    (s / "contenido_chunks" / "chunk_001.json").write_text(json.dumps({"contenido": [
        {"publicar": True, "clip_id": c, "texto_linea1": "viejo", "texto_linea2": "",
         "rango_original": {"inicio": "00:00:10", "fin": "00:00:40"}} for c in (A, B, C)]}), encoding="utf-8")
    for c in (A, B, C):
        (s / "clips" / f"{c}.mp4").write_bytes(b"viejo")
        (s / "clips" / f"{c}.json").write_text(json.dumps({"listo_para_publicar": c == A}), encoding="utf-8")
    soltar = {c: threading.Event() for c in (A, B, C)}
    falla, cola, aprendido = set(), [], []

    def cortar(item, video_path, clip_path, carpeta, **k):
        assert soltar[clip_path.stem].wait(20)
        clip_path.write_bytes(b"a medias" if clip_path.stem in falla else item["texto_linea1"].encode())
        return clip_path.stem not in falla, {"clip": clip_path.name, "listo_para_publicar": False}
    monkeypatch.setattr(ra, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(ra, "cortar_item", cortar)
    monkeypatch.setattr(recortes, "_aqui", threading.Semaphore(4))
    monkeypatch.setattr(ra, "_sacar_de_cola", lambda d, c, m: cola.append(c))
    monkeypatch.setattr(ra, "_registrar_correccion", lambda d, c, *a, **k: aprendido.append(c))
    monkeypatch.setattr(ra, "_encolar_publicacion", lambda *a, **k: None)
    monkeypatch.setattr(ra, "_guardar_evento_correccion", lambda *a, **k: None)
    monkeypatch.setattr(ra, "_load_config", lambda canal: ({}, None))
    yield s, soltar, falla, cola, aprendido
    for e in soltar.values():
        e.set()
    _esperar()


def _editar(clip, titulo):
    return ra.edit_clip(S, clip, None, titulo, None, None, None)


def _esperar():
    for h in threading.enumerate():
        if h.name.startswith("recorte-"):
            h.join(20)


def _vistas(s):
    return {v["clip_id"]: v for v in ra.list_clips(s)}


def test_responde_sin_esperar_el_corte(sesion):
    s, soltar, _, cola, _ = sesion
    t = time.monotonic()
    vista = _editar(A, "nuevo")
    assert time.monotonic() - t < 2
    assert vista["recorte"] == {"estado": "cortando", "titulo": ["nuevo", ""]}
    assert cola == [A] and not vista["listo_para_publicar"]      # estaba aprobado: el video viejo ya no sale
    assert (s / "clips" / f"{A}.mp4").read_bytes() == b"viejo" and recortes.sesiones() == {S}
    version = vista["video_version"]
    time.sleep(0.02)
    soltar[A].set()
    _esperar()
    vista = _vistas(s)[A]
    assert vista["recorte"] is None and vista["texto_linea1"] == "nuevo" and vista["video_version"] != version
    assert (s / "clips" / f"{A}.mp4").read_bytes() == b"nuevo" and not recortes.sesiones()
    assert not (s / recortes.ARCHIVO).exists() and not list((s / "clips").glob(".recorte_*"))


def test_cambios_a_la_vez_se_conservan_todos(sesion):
    """El caso real: se editan dos clips seguidos y mientras tanto se descarta otro."""
    s, soltar, _, _, _ = sesion
    _editar(A, "uno")
    _editar(B, "dos")
    ra.discard_clip(S, C, None, None, "aburrido")
    soltar[B].set()
    time.sleep(0.1)
    soltar[A].set()
    _esperar()
    v = _vistas(s)
    assert (v[A]["texto_linea1"], v[B]["texto_linea1"], v[C]["descartado"]) == ("uno", "dos", True)
    final = json.loads((s / "contenido_final.json").read_text(encoding="utf-8"))["contenido"]
    assert {c["clip_id"]: c["texto_linea1"] for c in final} == {A: "uno", B: "dos", C: "viejo"}


def test_si_el_corte_falla_el_clip_queda_como_estaba(sesion):
    s, soltar, falla, _, aprendido = sesion
    falla.add(B)
    _editar(B, "nuevo")
    soltar[B].set()
    _esperar()
    vista = _vistas(s)[B]
    assert vista["recorte"]["estado"] == "error" and "FFmpeg" in vista["recorte"]["error"]
    assert vista["texto_linea1"] == "viejo" and (s / "clips" / f"{B}.mp4").read_bytes() == b"viejo"
    assert not aprendido and not recortes.sesiones()
    ra.approve_clip(S, B)      # se puede seguir con él, y el aviso ya no hace falta
    assert _vistas(s)[B]["recorte"] is None


def test_un_clip_en_corte_no_se_toca(sesion):
    from fastapi.testclient import TestClient

    from app.main import app
    _editar(A, "nuevo")
    api, base = TestClient(app), f"/sessions/{S}/clips/{A}"
    for ruta, cuerpo in (("approve", {}), ("discard", {}), ("edit", {"texto_linea1": "otro"})):
        r = api.post(f"{base}/{ruta}", json=cuerpo)
        assert r.status_code == 409 and "re-cortando" in r.json()["detail"]


def test_un_corte_interrumpido_se_avisa(sesion):
    s, *_ = sesion
    (s / recortes.ARCHIVO).write_text(json.dumps({A: {"estado": "cortando", "titulo": ["x", ""]}}), encoding="utf-8")
    vista = _vistas(s)[A]
    assert vista["recorte"] == {"estado": "error", "error": recortes.INTERRUMPIDO} and vista["texto_linea1"] == "viejo"


def test_la_maquina_no_se_apaga_con_un_corte_en_marcha(sesion, monkeypatch):
    from app.directos import turno
    monkeypatch.setattr(turno, "_capturas", lambda: [])
    _, soltar, *_ = sesion
    assert not turno.trabajando()
    _editar(A, "nuevo")
    assert turno.trabajando()
    soltar[A].set()
    _esperar()
    assert not turno.trabajando()
