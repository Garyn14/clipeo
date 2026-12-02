"""
test_repetidos.py — CLIP-82: aviso de momento repetido en la revisión. Sin red: sesiones y correcciones de ejemplo.
"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from investigacion import comun, repetidos as rp

AHORA = datetime(2026, 11, 22, 12)
NICHO = "franco_vidal"

TRANSCRIPCION = """[00:10] Franco Vidal (Alcalde Streamer): "Nos acusan de gastar 35 millones en fiestas"
[00:20] Franco Vidal (Alcalde Streamer): "Eso es mentira, la Contraloría no encontró nada"
[05:00] Franco Vidal (Alcalde Streamer): "Recibimos Ate con 80 millones de deuda"
[05:10] Franco Vidal (Alcalde Streamer): "Pagamos la deuda que dejaron los anteriores"
[09:00] Franco Vidal (Alcalde Streamer): "Vamos a pintar los cerros con plantas"
"""


def _sesion(stream: Path, nombre: str, clips: list[dict]) -> Path:
    d = stream / nombre
    (d / "chunks" / "chunk_001").mkdir(parents=True)
    (d / "chunks" / "chunk_001" / "transcripcion_enriquecida.txt").write_text(TRANSCRIPCION, encoding="utf-8")
    (d / "contenido_final.json").write_text(json.dumps({"contenido": clips}, ensure_ascii=False), encoding="utf-8")
    (d / "pipeline_estado.json").write_text(json.dumps({"config": NICHO}), encoding="utf-8")
    return d


def _clip(clip_id, l1, l2, en_juego, inicio, fin):
    return {"clip_id": clip_id, "texto_linea1": l1, "texto_linea2": l2,
            "juez": {"en_juego": en_juego}, "rango_original": {"inicio": inicio, "fin": fin}}


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    stream = tmp_path / "stream_data"
    _sesion(stream, "s1", [
        _clip("clip_c001_01", "Franco Vidal desmiente los 35 millones", "y dice que es mentira",
              "Lo acusan de gastar 35 millones en fiestas", "00:00:05", "00:00:30"),
        _clip("clip_c001_02", "Franco Vidal recibió Ate", "con 80 millones de deuda",
              "La deuda de 80 millones que dejaron", "00:04:55", "00:05:20"),
    ])
    carpeta = comun.carpeta_nicho(NICHO)
    carpeta.mkdir(parents=True)
    filas = [{"fecha": (AHORA - timedelta(days=1)).isoformat(), "session_id": "s1", "clip_id": c, "accion": "aprobado",
              "juez": {}, "titulo_final": None} for c in ("clip_c001_01", "clip_c001_02")]
    filas.append({"fecha": (AHORA - timedelta(days=60)).isoformat(), "session_id": "s1", "clip_id": "clip_c001_02",
                  "accion": "descartado"})          # una decisión vieja anterior: manda la última por fecha de archivo
    (carpeta / "correcciones.jsonl").write_text("\n".join(json.dumps(f) for f in filas[::-1]), encoding="utf-8")
    return stream


def test_texto_rango_toma_lo_dicho_en_el_rango():
    t = rp.texto_rango(TRANSCRIPCION, 295, 320)
    assert "80 millones de deuda" in t and "35 millones" not in t


def test_clip_de_otra_sesion_sobre_el_mismo_tema_se_marca(datos):
    nueva = _sesion(datos, "s2", [
        _clip("clip_c001_01", "Franco Vidal responde a la prensa", "por los 35 millones en fiestas",
              "Lo acusan de gastar 35 millones en fiestas", "00:00:05", "00:00:30"),
        _clip("clip_c001_02", "Franco Vidal quiere pintar", "los cerros con plantas",
              "Promesa de pintar los cerros", "00:08:55", "00:09:10"),
    ])
    p = rp.parecidos(NICHO, nueva, datos, ahora=AHORA)
    # el más parecido es el de los 35 millones (con 2 clips en la ventana "millones" pesa de más: la calibración real
    # con la tanda de Franco está en docs/tickets/CLIP-82.md)
    assert p["clip_c001_01"][0]["clip_id"] == "clip_c001_01" and p["clip_c001_01"][0]["session_id"] == "s1"
    assert "clip_c001_02" not in p                       # tema distinto: sin aviso


def test_no_se_compara_consigo_mismo_ni_fuera_de_la_ventana(datos):
    misma = datos / "s1"
    p = rp.parecidos(NICHO, misma, datos, ahora=AHORA)
    assert all(x["clip_id"] != cid for cid, lista in p.items() for x in lista)
    assert rp.parecidos(NICHO, misma, datos, ahora=AHORA + timedelta(days=rp.DIAS_VENTANA + 2)) == {}


def test_la_revision_trae_los_parecidos(datos, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers import clips as router
    from app.services import clip_index

    monkeypatch.setattr(router, "STREAM_DATA", datos)
    nueva = _sesion(datos, "s3", [_clip("clip_c001_01", "Franco Vidal recibió Ate", "con 80 millones de deuda",
                                        "La deuda de 80 millones", "00:04:55", "00:05:20")])
    monkeypatch.setattr(clip_index, "list_clips", lambda d: [{"clip_id": "clip_c001_01"}])
    monkeypatch.setattr(rp, "datetime", type("D", (), {"now": staticmethod(lambda: AHORA),
                                                     "fromisoformat": staticmethod(datetime.fromisoformat)}))
    r = TestClient(app).get(f"/sessions/{nueva.name}/clips").json()
    assert r[0]["parecidos"] and r[0]["parecidos"][0]["clip_id"] == "clip_c001_02"
