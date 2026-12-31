"""CLIP-177: la máquina de AWS procesa de madrugada con un tope, retoma lo que falló una vez y se apaga cuando nadie la usa."""

import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "legacy" / "backend"), str(RAIZ / "legacy")]
os.environ["PUBLICACION_MOTOR"] = "0"
os.environ["DIRECTOS_MOTOR"] = "0"

from app import puerta  # noqa: E402
from app.directos import nube, turno, vigilante  # noqa: E402
from app.services import pipeline_runner  # noqa: E402

NOCHE = datetime(2027, 1, 2, 3, 5)
TARDE = datetime(2027, 1, 2, 17, 0)
CAP = "directo_tio_yolu_x_2026123{}_200000"


@pytest.fixture
def m(tmp_path, monkeypatch):
    """La máquina con el pipeline simulado: `m.corriendo` son las sesiones vivas."""
    for mod in (nube, vigilante, turno):
        monkeypatch.setattr(mod, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(vigilante, "MAX_PROCESOS", 1)
    monkeypatch.setattr(vigilante, "procesar_en_segundo_plano", vigilante.procesar_trozos)
    monkeypatch.setattr(turno, "_ultimo_trabajo", 0.0)
    monkeypatch.setattr(puerta, "ultimo_uso", 0.0)
    monkeypatch.setenv("TURNO_APAGAR", str(tmp_path / "apagar"))
    for k in ("TURNO_HORAS", "TURNO_TOPE_H", "TURNO_REPOSO_MIN"):
        monkeypatch.delenv(k, raising=False)
    nube._estado.update(capturas=[], errores={}, error=None, descargando=None)

    class M:
        dir, corriendo, relanzadas, correos = tmp_path, {}, [], []

        def captura(self, n=0, minutos=(30,), origen="nube", bytes_=10**7):
            carpeta = tmp_path / CAP.format(n)
            carpeta.mkdir()
            t0, trozos = datetime(2026, 12, 30 + n, 20), []
            for i, mins in enumerate(minutos, 1):
                trozos.append({"id": f"trozo_{i:03d}", "archivo": f"trozo_{i:03d}.mp4", "inicio": t0.isoformat(),
                               "fin": (t0 + timedelta(minutes=mins)).isoformat(), "bytes": bytes_, "estado": "listo"})
                t0 += timedelta(minutes=mins)
            (carpeta / "captura_estado.json").write_text(json.dumps({
                "nicho": "tio_yolu", "plataforma": "tiktok", "usuario": "x", "origen": origen, "estado": "terminado",
                "inicio": trozos[0]["inicio"], "trozos": trozos}), encoding="utf-8")
            return carpeta.name

        def termina(self, estado="completado", pasos=None, ts=NOCHE):
            """Acaba lo que corre y deja su estado en el disco."""
            for sesion in list(self.corriendo):
                (tmp_path / sesion).mkdir(exist_ok=True)
                (tmp_path / sesion / "pipeline_estado.json").write_text(json.dumps(
                    {"pasos": {"plan": {"estado": "ok"}}, "chunks": {"chunk_001": {"estado": estado, "pasos": pasos or {}}}}), encoding="utf-8")
                del self.corriendo[sesion]
            for f in tmp_path.glob("*/procesados.json"):      # la hora real de la marca no importa aquí
                d = json.loads(f.read_text(encoding="utf-8"))
                f.write_text(json.dumps({k: {**v, "ts": ts.isoformat()} for k, v in d.items()}), encoding="utf-8")

        def noche_completa(self, ahora=NOCHE, vueltas=30, **k):
            hechas = []
            for _ in range(vueltas):
                if turno.tick(ahora, 100.0) != "trabajando":
                    break
                hechas += list(self.corriendo)
                self.termina(**k)
            return hechas

    x = M()
    x.corriendo, x.relanzadas, x.correos = {}, [], []
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: dict(x.corriendo))

    def lanzar(video, sesion, nicho):
        assert not x.corriendo, "dos a la vez no caben en la memoria"
        x.corriendo[sesion] = "r"
        return "r"

    def relanzar(sesion, reintentar=None, chunks=None):
        if not (tmp_path / sesion / "pipeline_estado.json").exists():
            raise FileNotFoundError(sesion)
        x.relanzadas.append((sesion, reintentar, chunks))
        x.corriendo[sesion] = "r"
    monkeypatch.setattr(pipeline_runner, "launch_trozo", lanzar)
    monkeypatch.setattr(pipeline_runner, "relaunch", relanzar)

    class Aws:
        def get_caller_identity(self):
            return {"Account": "1"}

        def publish(self, **k):
            x.correos.append(k["Message"])
    boto3 = pytest.importorskip("boto3")
    monkeypatch.setattr(boto3, "client", lambda *a, **k: Aws())
    return x


def test_de_noche_procesa_del_mas_antiguo_al_mas_nuevo_y_se_apaga(m):
    nuevo, viejo = m.captura(1), m.captura(0, (30, 20))
    assert m.noche_completa() == [f"{viejo}_c001", f"{viejo}_c002", f"{nuevo}_c001"]
    assert turno.tick(NOCHE, 100 + 19 * 60) == "en espera" and not (m.dir / "apagar").exists()
    assert turno.tick(NOCHE, 100 + 21 * 60) == "apagando" and (m.dir / "apagar").exists() and m.correos == []


def test_el_tope_es_de_2_horas_y_lo_demas_pasa_a_la_noche_siguiente(m):
    c = m.captura(0, (30,) * 6)
    assert len(m.noche_completa()) == 4
    assert turno.tick(NOCHE + timedelta(hours=1), 100.0) == "en espera"      # la misma noche no pide más
    assert m.noche_completa(NOCHE + timedelta(days=1)) == [f"{c}_c005", f"{c}_c006"]


def test_lo_pedido_que_no_alcanzo_a_empezar_gasta_el_cupo_de_hoy(m):
    c = m.captura(0, (60, 60, 60))
    nube.pedir_proceso(c, ["trozo_001"])      # lo pidió el operador o se cortó ayer
    assert m.noche_completa() == [f"{c}_c001", f"{c}_c002"]


def test_un_trozo_mas_largo_que_el_tope_no_se_queda_para_siempre(m):
    c = m.captura(0, (150, 30))
    assert m.noche_completa() == [f"{c}_c001"]


def test_de_dia_no_procesa_solo_pero_si_lo_que_se_pide(m):
    c = m.captura(0, (30, 30))
    assert turno.tick(TARDE, 0.0) == "en espera" and not m.corriendo
    nube.pedir_proceso(c, ["trozo_002"])
    assert m.noche_completa(TARDE) == [f"{c}_c002"]


def test_no_toca_lo_grabado_por_la_pc_ni_los_trozos_minimos(m):
    m.captura(0, origen=None)
    m.captura(1, bytes_=1000)
    assert m.noche_completa() == []


def test_no_se_apaga_con_alguien_en_el_panel_ni_bajando_un_directo(m, monkeypatch):
    monkeypatch.setattr(puerta, "ultimo_uso", 5000.0)
    assert turno.tick(TARDE, 5000 + 19 * 60) == "en espera"
    nube._estado["descargando"] = "algo"
    assert turno.tick(TARDE, 9000.0) == "trabajando"
    nube._estado["descargando"] = None
    assert turno.tick(TARDE, 9000 + 21 * 60) == "apagando"


def test_lo_que_falla_se_retoma_una_vez_en_su_paso_y_despues_avisa(m):
    c = m.captura(0)
    m.noche_completa(estado="fallido", pasos={"transcripcion": {"estado": "ok"}, "agente1": {"estado": "error"}})
    assert m.relanzadas == [(f"{c}_c001", "agente1", ["chunk_001"])]
    assert turno.tick(NOCHE, 9000.0) == "apagando" and len(m.correos) == 1 and f"{c}_c001" in m.correos[0]
    assert turno.tick(NOCHE, 9001.0) == "apagando" and len(m.correos) == 1      # un correo por noche


def test_lo_que_se_corto_a_la_mitad_se_retoma_aunque_no_haya_anotado_nada(m):
    c = m.captura(0)
    turno.tick(NOCHE, 0.0)
    (m.dir / f"{c}_c001").mkdir()
    m.corriendo.clear()      # se apagó la máquina
    (m.dir / c / "procesados.json").write_text(json.dumps({"trozo_001": {"sesion": f"{c}_c001", "ts": NOCHE.isoformat()}}))
    assert turno.tick(NOCHE + timedelta(days=1), 0.0) == "trabajando" and list(m.corriendo) == [f"{c}_c001"]
    m.termina()
    assert turno._a_medias(NOCHE) == [] and m.relanzadas == []


def test_una_sesion_que_borro_el_operador_no_vuelve(m):
    m.captura(0)
    turno.tick(NOCHE, 0.0)
    m.corriendo.clear()
    assert turno._a_medias(NOCHE) == []


def test_si_el_correo_falla_igual_se_apaga(m, monkeypatch):
    nube._estado["errores"] = {"directo_x": "no hay espacio"}
    monkeypatch.setattr(turno, "_avisar", lambda a: 1 / 0)
    assert turno.tick(NOCHE, 9000.0) == "apagando"


def test_en_la_pc_no_hace_nada(monkeypatch):
    monkeypatch.delenv("DIRECTOS_TRAER", raising=False)
    monkeypatch.setattr(turno, "_hilo", None)
    turno.iniciar()
    assert turno._hilo is None


def test_solo_cuenta_como_uso_quien_toca_el_panel(monkeypatch):
    monkeypatch.setattr(puerta, "ultimo_uso", 0.0)
    monkeypatch.setattr(puerta.acceso, "configurado", lambda: True)
    monkeypatch.setattr(puerta.acceso, "usuario_de", lambda f: "ana" if f == "buena" else None)

    def pedir(ficha, *extra):
        return puerta._revisar({"type": "http", "method": "GET", "path": "/sessions",
                                "headers": [(b"cookie", f"clipeo_sesion={ficha}".encode()), *extra]})
    assert pedir("mala")[0] == 401 and puerta.ultimo_uso == 0
    assert pedir("buena", (b"x-clipeo-quieto", b"1")) is None and puerta.ultimo_uso == 0
    assert pedir("buena") is None and puerta.ultimo_uso > 0


def test_las_horas_de_aws_y_de_la_maquina_coinciden():
    texto = (RAIZ / "infra/aws/maquina.py").read_text(encoding="utf-8")
    desde, hasta = (int(re.search(rf'"clipeo-maquina-{n}": \((\d+),', texto).group(1)) for n in ("encender", "apagar"))
    assert [turno.en_turno(NOCHE.replace(hour=h)) for h in (desde - 1, desde, hasta - 1, hasta)] == [False, True, True, False]
