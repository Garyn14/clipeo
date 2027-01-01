"""CLIP-181: de madrugada, la máquina de AWS procesa sola los directos grabados de Kick, dentro del mismo cupo que los de TikTok."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from test_turno import NOCHE, TARDE, m  # noqa: F401 — la máquina simulada
from app.directos import kick_noche, limpieza, nube, turno
from investigacion import comun, fuentes_estaticas as fe, tipos_fuente as tf

F = "zapatillas_peru"


@pytest.fixture
def k(m, tmp_path, monkeypatch):  # noqa: F811
    raiz = tmp_path / "raiz"
    monkeypatch.setattr(comun, "RAIZ", raiz)
    monkeypatch.setenv("CLIPEO_EXCLUSION", str(tmp_path / "ex.yaml"))
    monkeypatch.setenv("DIRECTOS_TRAER", f"{F},tio_yolu")
    monkeypatch.setattr(fe, "_stream_data", lambda: tmp_path)
    for mod in (kick_noche, limpieza):
        monkeypatch.setattr(mod, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(limpieza, "hacer_sitio", lambda n: True)
    d = comun.carpeta_nicho(F)
    d.mkdir(parents=True)

    def canal(**extra):
        (d / "fuentes.yaml").write_text(json.dumps({"canales": [
            {"nombre": "FritzSport", "plataforma": "kick", "url": "https://kick.com/fritzsport", "rol": "propio", "activo": True, **extra},
            {"nombre": "YT", "url": "https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx", "rol": "propio"}]}))
    canal()
    m.canal, m.videos, m.llamadas = canal, [], 0

    def leer(c):
        assert c["plataforma"] == "kick"
        m.llamadas += 1
        if isinstance(m.videos, Exception):
            raise m.videos
        return m.videos
    monkeypatch.setattr(fe, "leer_canal", leer)

    def video(n, minutos=30):
        return {"id": f"01a2b473-0000-0000-0000-{n:012d}", "url": f"https://kick.com/fritzsport/videos/01a2b473-0000-0000-0000-{n:012d}",
                "titulo": f"Directo {n}", "descripcion": "", "duracion_s": minutos * 60,
                "publicado": datetime(2026, 12, 28, tzinfo=timezone.utc) + timedelta(hours=3 * n)}
    m.video = video
    m.ses = lambda n: f"{datetime.now():%Y%m%d}_propio_01a2b473-0000-0000-0000-{n:012d}"
    m.estados = lambda: {int(i[-12:]): f["estado"] for i, f in fe.estado_actual(fe.leer_historial(F)).items()}
    return m


def test_procesa_lo_de_kick_del_mas_antiguo_al_mas_nuevo_y_se_apaga(k):
    k.videos = [k.video(2), k.video(1)]
    assert k.noche_completa() == [k.ses(1), k.ses(2)]
    assert turno.tick(NOCHE, 100.0 + 240) == "apagando" and k.correos == []
    assert k.estados() == {1: "procesado", 2: "procesado"} and k.llamadas == 1
    assert k.noche_completa(NOCHE + timedelta(days=1)) == [] and k.llamadas == 2      # la noche siguiente no repite


def test_comparte_el_cupo_con_tiktok_y_va_primero(k):
    k.videos = [k.video(n) for n in range(3)]
    tiktok = [k.captura(n, nicho=F) for n in range(2)]
    yolu = k.captura(5)
    assert k.noche_completa() == [*(k.ses(n) for n in range(3)), f"{tiktok[0]}_c001", f"{yolu}_c001"]


def test_pasado_el_cupo_espera_a_la_noche_siguiente_y_los_cortos_no_cuentan(k):
    k.videos = [k.video(n, 5 if n == 1 else 30) for n in range(7)] + [k.video(8, 2)]      # 2 minutos: no da para clips
    assert k.noche_completa() == [k.ses(n) for n in range(5)]
    assert k.estados()[5] == "nuevo" and 8 not in k.estados()      # se ve en Fuentes, por si se quiere procesar a mano
    assert k.noche_completa(NOCHE + timedelta(days=1)) == [k.ses(5), k.ses(6)]


def test_no_toca_lo_descartado_ni_lo_ya_procesado(k):
    k.videos = [k.video(n) for n in range(3)]
    fe._guardar_historial(F, [{"id": k.video(0)["id"], "estado": "descartado", "por": "operador"}, {"id": k.video(1)["id"], "estado": "procesado"}])
    assert k.noche_completa() == [k.ses(2)]


@pytest.mark.parametrize("apagado", [{"activo": False}, {"rol": "medios"}])
def test_canal_apagado_o_ajeno_no_se_mira(k, apagado):
    k.canal(**apagado)
    k.videos = [k.video(0)]
    assert k.noche_completa() == [] and k.llamadas == 0


def test_cliente_que_no_esta_en_la_nube_no_se_mira(k, monkeypatch):
    monkeypatch.setenv("DIRECTOS_TRAER", "tio_yolu")
    k.videos = [k.video(0)]
    assert k.noche_completa() == [] and k.llamadas == 0


@pytest.mark.parametrize("corrido, repetido", [(0, True), (10, True), (25, False)])
def test_lo_que_ya_se_grabo_desde_tiktok_no_se_repite(k, corrido, repetido):
    v = k.video(0)
    ini = v["publicado"] + timedelta(minutes=corrido)
    nube._estado["capturas"] = [{"captura": "a", "estado": "grabando", "nicho": F, "inicio": ini.isoformat(), "fin": (ini + timedelta(hours=1)).isoformat()}]
    k.videos = [v]
    assert k.noche_completa() == ([] if repetido else [k.ses(0)])
    assert k.estados()[0] == ("descartado" if repetido else "procesado")


def test_si_kick_no_responde_insiste_y_despues_avisa_sin_frenar_lo_demas(k):
    k.videos = tf.FuenteError("Kick no respondió")
    c = k.captura(0)
    assert k.noche_completa() == [f"{c}_c001"]
    for i in range(3):
        turno.tick(NOCHE, 101.0 + i)
    assert k.llamadas == 3 and turno.tick(NOCHE, 5000.0) == "apagando" and "Kick de zapatillas_peru" in k.correos[0]


def test_sin_espacio_lo_deja_para_otra_noche_y_avisa(k, monkeypatch):
    monkeypatch.setattr(limpieza, "hacer_sitio", lambda n: False)
    k.videos = [k.video(0)]
    assert k.noche_completa() == [] and k.estados() == {0: "nuevo"}
    assert turno.tick(NOCHE, 5000.0) == "apagando" and "espacio" in k.correos[0]


def test_lo_que_falla_se_retoma_una_vez_y_avisa(k):
    k.videos = [k.video(0)]
    k.noche_completa(estado="fallido", pasos={"agente1": {"estado": "error"}})
    assert k.relanzadas == [(k.ses(0), "agente1", ["chunk_001"])] and k.estados() == {0: "error"}
    assert turno.tick(NOCHE, 9000.0) == "apagando" and k.ses(0) in k.correos[0]


def test_si_se_corta_a_la_mitad_sigue_la_noche_siguiente(k, monkeypatch):
    k.videos = [k.video(0)]
    turno.tick(NOCHE, 0.0)
    assert list(k.corriendo) == [k.ses(0)] and k.estados() == {0: "procesando"}
    (k.dir / k.ses(0)).mkdir()
    k.corriendo.clear()      # las 4:00: se apagó sin anotar nada
    filas = fe.leer_historial(F)
    fe._guardar_historial(F, [{**f, **({"inicio": NOCHE.isoformat()} if "inicio" in f else {})} for f in filas])
    assert turno.tick(NOCHE + timedelta(days=1), 0.0) == "trabajando" and list(k.corriendo) == [k.ses(0)]
    k.termina()
    turno.tick(NOCHE + timedelta(days=1), 1.0)
    assert k.estados() == {0: "procesado"}


def test_de_dia_no_hace_nada_y_la_cola_de_anoche_no_la_mantiene_encendida(k):
    k.videos = [k.video(0)]
    (k.dir / turno.ARCHIVO).write_text(json.dumps({"noche": "2027-01-02", "directos": {}, "kick": {"cola": [{"nicho": F, "id": "x"}]}}))
    assert turno.tick(TARDE, 21 * 60) == "apagando" and k.llamadas == 0


def test_la_limpieza_incluye_lo_de_kick(k, monkeypatch):
    monkeypatch.setenv("LIMPIEZA_VIDEOS", "1")
    monkeypatch.setenv("DIRECTOS_MOTOR", "0")
    s = k.dir / "20270101_propio_x"
    s.mkdir()
    (s / "stream_completo.mp4").write_bytes(b"x")
    (s / "metadata.json").write_text(json.dumps({"extractor": "kick_vod_clipeo"}))
    (s / "pipeline_estado.json").write_text(json.dumps({"pasos": {"fin": {"estado": "ok", "fin": "2027-01-01T10:00:00"}}}))
    assert limpieza.limpiar(datetime(2027, 1, 2)) == 0 and limpieza.limpiar(datetime(2027, 1, 4)) == 1
