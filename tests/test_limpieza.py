"""CLIP-179: en la máquina de AWS se borra el original de lo ya revisado, y nada más."""

import json
import os
import sys
from collections import namedtuple
from datetime import datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "legacy" / "backend"), str(RAIZ / "legacy")]
os.environ["PUBLICACION_MOTOR"] = "0"
os.environ["DIRECTOS_MOTOR"] = "0"

from app.directos import limpieza, lista, nube, vigilante  # noqa: E402
from app.services import pipeline_runner  # noqa: E402

AHORA = datetime(2027, 1, 10, 12)


@pytest.fixture
def m(tmp_path, monkeypatch):
    for mod in (limpieza, vigilante, nube, lista):
        monkeypatch.setattr(mod, "STREAM_DATA", tmp_path)
    monkeypatch.setenv("DIRECTOS_TRAER", "tio_yolu")
    monkeypatch.setenv("DIRECTOS_MOTOR", "0")
    monkeypatch.setenv("LIMPIEZA_VIDEOS", "1")
    monkeypatch.delenv("LIMPIEZA_DIAS", raising=False)

    class M:
        dir, activas, libre, miniaturas = tmp_path, {}, 100, []

        def directo(self, nombre, *trozos, origen="nube"):
            """Cada trozo: días desde que se revisó, o el estado en que está."""
            carpeta = tmp_path / f"directo_tio_yolu_{nombre}"
            carpeta.mkdir()
            marcas, lista_ = {}, []
            for i, t in enumerate(trozos, 1):
                tid, sesion = f"trozo_{i:03d}", f"{carpeta.name}_c{i:03d}"
                (carpeta / f"{tid}.mp4").write_bytes(b"x" * 10)
                lista_.append({"id": tid, "archivo": f"{tid}.mp4", "estado": "listo"})
                if t == "sin procesar":
                    continue
                marcas[tid] = {"sesion": sesion, "ts": (AHORA - timedelta(days=5)).isoformat()}
                if t == "sesion borrada":
                    continue
                fin = {"estado": "ok", "fin": (AHORA - timedelta(days=t)).isoformat()} if not isinstance(t, str) else {"estado": t, "fin": None}
                (tmp_path / sesion / "clips").mkdir(parents=True)
                (tmp_path / sesion / "clips" / "a.mp4").write_bytes(b"clip")
                (tmp_path / sesion / "pipeline_estado.json").write_text(json.dumps({"pasos": {"fin": fin}}))
            (carpeta / "procesados.json").write_text(json.dumps(marcas))
            (carpeta / "captura_estado.json").write_text(json.dumps({"nicho": "tio_yolu", "origen": origen, "trozos": lista_}))
            return carpeta

        def quedan(self):
            return sorted(f"{f.parent.name.rsplit('_', 1)[-1]}/{f.stem[-1]}" for f in tmp_path.glob("directo_*/trozo_*.mp4"))

    x = M()
    x.activas, x.miniaturas = {}, []
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: dict(x.activas))
    monkeypatch.setattr(lista, "miniatura", lambda c: x.miniaturas.append(c))
    uso = namedtuple("uso", "free")
    monkeypatch.setattr(limpieza.shutil, "disk_usage", lambda p: uso(x.libre + 10 * (x.total - len(list(tmp_path.glob("directo_*/trozo_*.mp4"))))))
    x.total = 0
    return x


def test_borra_a_los_2_dias_de_revisado_y_conserva_todo_lo_demas(m):
    c = m.directo("a", 3, 2, 1)
    assert limpieza.limpiar(AHORA) == 2 and m.quedan() == ["a/3"]
    assert (c / "captura_estado.json").exists() and (c / "procesados.json").exists() and m.miniaturas == [c.name] * 2
    assert len(list(m.dir.glob("*/clips/a.mp4"))) == 3
    notas = [json.loads(x) for x in (m.dir / "_limpieza.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [n["video"][-13:] for n in notas] == ["trozo_001.mp4", "trozo_002.mp4"] and notas[0]["motivo"] == "plazo cumplido"
    assert limpieza.limpiar(AHORA) == 0


def test_nunca_borra_lo_que_todavia_hace_falta(m):
    m.directo("a", "sin procesar", "pendiente", "error", "esperando")
    m.directo("pc", 30, origen=None)
    c = m.directo("b", 30)
    m.activas[f"{c.name}_c001"] = "r"
    m.directo("c", 30)
    (m.dir / "directo_tio_yolu_c_c001" / "pipeline_estado.json").write_text("{roto")
    antes = m.quedan()
    m.libre = 0
    assert limpieza.limpiar(AHORA) == 0 and not limpieza.hacer_sitio(5) and m.quedan() == antes


def test_si_el_operador_borro_la_sesion_tambien_se_va_el_video(m):
    m.directo("a", "sesion borrada")
    assert limpieza.limpiar(AHORA) == 1


@pytest.mark.parametrize("variable, valor", [("LIMPIEZA_VIDEOS", None), ("LIMPIEZA_VIDEOS", "0"), ("DIRECTOS_TRAER", None), ("DIRECTOS_MOTOR", "1")])
def test_apagada_o_en_la_pc_no_borra_nada(m, monkeypatch, variable, valor):
    m.directo("a", 30)
    monkeypatch.delenv(variable) if valor is None else monkeypatch.setenv(variable, valor)
    m.libre = 0
    assert limpieza.limpiar(AHORA) == 0 and not limpieza.hacer_sitio(5) and m.quedan() == ["a/1"]


def test_si_falta_sitio_adelanta_solo_lo_necesario_empezando_por_lo_mas_antiguo(m):
    m.directo("a", 0.1, 1, 0.5)
    m.total, m.libre = 3, 5
    assert limpieza.hacer_sitio(5) and len(m.quedan()) == 3      # ya cabía
    assert limpieza.hacer_sitio(15) and m.quedan() == ["a/1", "a/3"]


def test_si_ni_borrando_alcanza_no_borra(m):
    m.directo("a", 1, 1)
    m.total, m.libre = 2, 5
    assert not limpieza.hacer_sitio(1000) and len(m.quedan()) == 2


def test_un_fallo_al_limpiar_no_impide_traer_directos(m, monkeypatch):
    monkeypatch.setattr(limpieza, "limpiar", lambda: 1 / 0)
    nube._limpiar()
