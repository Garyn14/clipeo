"""CLIP-160: revisión diaria de la cola — la IA elige los temas que no pueden esperar y la cola los intercala."""

import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["PUBLICACION_MOTOR"] = os.environ["DIRECTOS_MOTOR"] = "0"
os.environ["MEDICION_MOTOR"] = os.environ["REVISION_COLA_MOTOR"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from agentes import revision_cola as ia  # noqa: E402
from app.publicacion import cola, cuentas, db, horarios, motor  # noqa: E402
from app.services import revision_cola as rc  # noqa: E402

S, NICHO, HOY = "directo_tio_yolu_x_20261226_101010_c001", "tio_yolu", date(2026, 12, 27)
FIN = "2026-12-31T23:59:00-05:00"


# ── La respuesta de la IA ────────────────────────────────────

def _r(*elegidos):
    return "Aquí va:\n```json\n" + json.dumps({"elegidos": list(elegidos)}) + "\n```"


def test_interpreta_lo_valido_y_descarta_lo_demas():
    texto = _r({"n": 2, "tema": " convocatoria  2 de enero ", "hasta": "2027-01-02"},
               {"n": 1, "tema": "robo", "hasta": "2027-06-01"},          # se recorta a 15 días
               {"n": 3, "tema": "Navidad", "hasta": "2026-12-25"},       # ya pasó
               {"n": 9, "tema": "no existe", "hasta": "2027-01-01"},
               {"n": 4, "tema": "", "hasta": "2027-01-01"}, {"n": 4, "tema": "x", "hasta": "pronto"}, "basura")
    assert ia.interpretar(texto, 4, HOY) == {
        2: {"tema": "convocatoria 2 de enero", "hasta": date(2027, 1, 2)},
        1: {"tema": "robo", "hasta": HOY + timedelta(days=15)}}
    assert ia.interpretar('{"elegidos": []}', 4, HOY) == {}


@pytest.mark.parametrize("texto", ["no puedo", '{"otra": 1}', '{"elegidos": 3}', '{"elegidos": [', "[]"])
def test_una_respuesta_rara_es_un_error_no_una_cola_sin_temas(texto):
    with pytest.raises(ValueError):
        ia.interpretar(texto, 4, HOY)


def test_como_maximo_12_y_los_que_vencen_antes():
    texto = _r(*({"n": n, "tema": "t", "hasta": str(HOY + timedelta(days=n % 14))} for n in range(1, 31)))
    r = ia.interpretar(texto, 30, HOY)
    assert len(r) == ia.MAX_TEMAS and list(r)[:3] == [14, 28, 1]


# ── La cola ──────────────────────────────────────────────────

@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pub.db")
    monkeypatch.setenv("CLIPEO_REVISION_COLA", str(tmp_path / "estado"))
    monkeypatch.setattr(rc, "STREAM_DATA", tmp_path / "stream")
    monkeypatch.setattr(motor, "sincronizar_en_fondo", lambda: None)
    c = db.conectar()
    yield c
    c.close()


@pytest.fixture
def reloj(monkeypatch):
    class Reloj:
        ahora = datetime(2026, 12, 27, 9, 0, tzinfo=horarios.ZONA)
    r = Reloj()
    for modulo in (horarios, cola, cuentas):
        monkeypatch.setattr(modulo, "ahora", lambda: r.ahora)
    return r


def encolar(conn, clips, plataforma="tiktok"):
    for c in clips:
        cola.encolar(conn, S, c, NICHO, "x.mp4", f"título {c}", plataforma=plataforma)


def orden(conn, plataforma="tiktok"):
    return "".join(p["clip_id"] for p in cola.en_fila(conn, NICHO, plataforma))


def aplicar(conn, clips, hasta=FIN):
    return cola.aplicar_temas(conn, NICHO, {(S, c): ("tema " + c, hasta) for c in clips})


def pub(conn, clip, plataforma="tiktok"):
    return next(p for p in cola.en_fila(conn, NICHO, plataforma) if p["clip_id"] == clip)


def test_un_tema_si_y_uno_no_en_todas_las_plataformas(conn, reloj):
    for p in db.PLATAFORMAS:
        encolar(conn, "abcdeXYZ", p)
    r = aplicar(conn, "XYZ")
    assert [orden(conn, p) for p in db.PLATAFORMAS] == ["XaYbZcde"] * 3
    assert r == {"nuevos": {(S, "X"), (S, "Y"), (S, "Z")}, "devueltos": set(), "remoto": False}
    assert pub(conn, "X")["prioridad_motivo"] == "tema X"


def test_primero_el_que_vence_antes(conn, reloj):
    encolar(conn, "abcXY")
    cola.aplicar_temas(conn, NICHO, {(S, "X"): ("x", FIN), (S, "Y"): ("y", "2026-12-28T23:59:00-05:00")})
    assert orden(conn) == "YaXbc"


def test_cada_dia_se_recalcula_sin_acumular(conn, reloj):
    encolar(conn, "abcXdY")
    aplicar(conn, "XY")
    antes = cola.en_fila(conn, NICHO, "tiktok")
    assert aplicar(conn, "XY") == {"nuevos": set(), "devueltos": set(), "remoto": False}
    assert cola.en_fila(conn, NICHO, "tiktok") == antes   # nada cambió: no hay nada que avisar a AWS
    assert aplicar(conn, "Y")["devueltos"] == {(S, "X")}
    assert orden(conn) == "YabcXd"
    aplicar(conn, "")
    assert orden(conn) == "abcXdY"


def test_si_hay_mas_temas_que_clips_normales(conn, reloj):
    encolar(conn, "aXYZ")
    aplicar(conn, "XYZ")
    assert orden(conn) == "XaYZ"
    encolar(conn, "b")
    assert orden(conn) == "XaYZb"
    aplicar(conn, "")
    assert orden(conn) == "aXYZb"


def test_lo_que_el_operador_puso_primero_va_primero(conn, reloj):
    encolar(conn, "abcPX")
    cola.priorizar_clip(conn, S, "P", True)
    aplicar(conn, "XP")
    assert orden(conn) == "PXabc"
    assert not pub(conn, "P")["prioridad_auto"]
    encolar(conn, "Q")
    cola.priorizar_clip(conn, S, "Q", True)   # uno nuevo del operador también pasa antes que los temas
    assert orden(conn) == "PQXabc"


def test_lo_que_el_operador_quita_no_vuelve(conn, reloj):
    encolar(conn, "abX")
    aplicar(conn, "X")
    cola.priorizar_clip(conn, S, "X", False)
    aplicar(conn, "X")
    assert orden(conn) == "abX"


@pytest.mark.parametrize("direccion, esperado", [("abajo", "aXbc"), ("arriba", "aXbc")])
def test_lo_que_el_operador_mueve_se_queda_ahi(conn, reloj, direccion, esperado):
    encolar(conn, "abcX")
    aplicar(conn, "X")
    movido = "X" if direccion == "abajo" else "a"
    cola.mover(conn, pub(conn, movido)["id"], direccion)
    assert orden(conn) == esperado
    aplicar(conn, "X" if direccion == "arriba" else "")
    assert orden(conn) == esperado


def test_al_pasar_su_fecha_vuelve_a_su_lugar(conn, reloj):
    encolar(conn, "abX")
    aplicar(conn, "X")
    assert cola.vencer_prioridades(conn, datetime.fromisoformat(FIN) - timedelta(hours=1)) == 0
    assert cola.vencer_prioridades(conn, datetime.fromisoformat(FIN)) == 1
    assert orden(conn) == "abX"
    assert "pasó la fecha del tema «tema X»" in cola.eventos(conn, pub(conn, "X")["id"])[-1]["mensaje"]


def test_una_prioridad_del_operador_que_vencio_se_puede_volver_a_revisar(conn, reloj):
    encolar(conn, "abX")
    cola.priorizar_clip(conn, S, "X", True)
    cola.vencer_prioridades(conn, reloj.ahora + timedelta(days=5))
    assert not cola.es_del_operador(pub(conn, "X"))


def test_una_base_anterior_se_actualiza_sola(conn, reloj):
    encolar(conn, "ab")
    for columna in ("prioridad_motivo", "prioridad_auto", "orden_manual"):
        conn.execute(f"ALTER TABLE publicaciones DROP COLUMN {columna}")
    db._inicializadas.discard(str(db.DB_PATH))
    c = db.conectar()
    aplicar(c, "b")
    assert orden(c) == "ba"
    c.close()


# ── La revisión ──────────────────────────────────────────────

@pytest.fixture
def claude(monkeypatch):
    """IA falsa: `respuesta` es el texto o el error; guarda lo que se le mandó."""
    falso = SimpleNamespace(respuesta='{"elegidos": []}', pedidos=[])

    def create(**kw):
        falso.pedidos.append(kw)
        if isinstance(falso.respuesta, Exception):
            raise falso.respuesta
        return SimpleNamespace(content=[SimpleNamespace(text=falso.respuesta)], meta={"usage": {"input_tokens": 5}})
    falso.messages = SimpleNamespace(create=create)
    monkeypatch.setattr(ia, "get_client", lambda: falso)
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    return falso


def test_revisa_y_adelanta(conn, reloj, claude, tmp_path):
    carpeta = tmp_path / "stream" / S / "contenido_chunks"
    carpeta.mkdir(parents=True)
    (carpeta / "c001.json").write_text(json.dumps({"contenido": [
        {"clip_id": "b", "juez": {"en_juego": "abre convocatoria"}}, {"clip_id": "a"}]}), encoding="utf-8")
    encolar(conn, "ab")
    encolar(conn, "ab", "youtube")
    encolar(conn, "P")
    cola.priorizar_clip(conn, S, "P", True)
    claude.respuesta = _r({"n": 2, "tema": "convocatoria", "hasta": "2027-01-02"})
    r = rc.revisar(NICHO)
    assert claude.pedidos[0]["messages"][0]["content"].splitlines() == [
        "1. título a | grabado 2026-12-26", "2. título b | grabado 2026-12-26 | abre convocatoria"]   # sin P ni repetidos
    assert "Hoy es 2026-12-27" in claude.pedidos[0]["system"]
    assert "NUNCA elijas un clip que acusa" in claude.pedidos[0]["system"]
    assert orden(conn) == "Pba" and orden(conn, "youtube") == "ba"
    assert r["adelantados"] == [{"titulo": "título b", "tema": "convocatoria", "hasta": "2027-01-02"}]
    assert rc.estado(NICHO) == {**r, "en_curso": False}
    rc.revisar(NICHO)
    assert "ADELANTADO: convocatoria (hasta 2027-01-02)" in claude.pedidos[1]["messages"][0]["content"]


@pytest.mark.parametrize("respuesta", ["perdón, no entendí", RuntimeError("sin sesión")])
def test_si_la_ia_falla_la_cola_queda_igual(conn, reloj, claude, respuesta):
    encolar(conn, "abX")
    aplicar(conn, "X")
    claude.respuesta = respuesta
    assert rc.revisar(NICHO)["error"]
    assert orden(conn) == "Xab"
    assert rc._toca(NICHO, "2026-12-27")   # se reintenta en la próxima hora…
    rc.revisar(NICHO), rc.revisar(NICHO)
    assert not rc._toca(NICHO, "2026-12-27")   # …hasta 3 veces al día
    assert rc._toca(NICHO, "2026-12-28")


@pytest.mark.parametrize("proveedor", ["anthropic", "manual"])
def test_nunca_usa_la_api(conn, reloj, claude, monkeypatch, proveedor):
    encolar(conn, "a")
    monkeypatch.setenv("AI_PROVIDER", proveedor)
    assert "solo usa Claude Code" in rc.revisar(NICHO)["error"]
    assert claude.pedidos == []


def test_una_vez_al_dia_y_solo_los_clientes_con_cola(conn, reloj, claude):
    cuentas.conectar(conn, NICHO, "simulado", nombre="prueba")
    cuentas.conectar(conn, "sin_cola", "simulado", nombre="otra")
    encolar(conn, "a")
    rc._detener.clear()
    rc.revisar_pendientes()
    rc.revisar_pendientes()
    assert len(claude.pedidos) == 1
    reloj.ahora += timedelta(days=1)
    rc.revisar_pendientes()
    assert len(claude.pedidos) == 2


def test_si_todo_lo_ordeno_el_operador_no_se_llama_a_la_ia(conn, reloj, claude):
    encolar(conn, "a")
    cola.priorizar_clip(conn, S, "a", True)
    assert rc.revisar(NICHO)["error"] is None
    assert claude.pedidos == []


def test_avisa_al_remoto_una_sola_vez(conn, reloj, claude, monkeypatch):
    avisos = []
    monkeypatch.setattr(motor, "sincronizar_en_fondo", lambda: avisos.append(1))
    encolar(conn, "abXY")
    conn.execute("UPDATE publicaciones SET remoto_pendiente = 1")
    claude.respuesta = _r({"n": 3, "tema": "x", "hasta": "2026-12-30"}, {"n": 4, "tema": "y", "hasta": "2026-12-30"})
    rc.revisar(NICHO)
    assert orden(conn) == "XaYb"
    claude.respuesta = _r({"n": 1, "tema": "x", "hasta": "2026-12-30"}, {"n": 3, "tema": "y", "hasta": "2026-12-30"})
    rc.revisar(NICHO)   # los mismos: no avisa
    assert avisos == [1]


def test_la_api(conn, reloj, claude, monkeypatch):
    from app.main import app
    from app.routers import publicaciones
    monkeypatch.setattr(publicaciones, "clientes", lambda: [NICHO])
    cliente = TestClient(app)
    assert cliente.get(f"/publicaciones/temas/{NICHO}").json() == {"en_curso": False}
    assert cliente.get("/publicaciones/temas/otro").status_code == 404
    assert cliente.post("/publicaciones/temas/otro/revisar").status_code == 404
    monkeypatch.setattr(rc, "revisar", lambda nicho: None)   # como si siguiera en curso
    try:
        assert cliente.post(f"/publicaciones/temas/{NICHO}/revisar").json()["en_curso"] is True
        assert cliente.post(f"/publicaciones/temas/{NICHO}/revisar").status_code == 409
    finally:
        rc._en_curso.clear()


def test_falta_y_no_coincide_con_un_video_en_la_maquina(monkeypatch):
    """CLIP-180: la máquina de la nube no se apaga de madrugada sin revisar, ni revisa mientras procesa un video."""
    from app.services import pipeline_runner
    hechos, activas = {}, {"s": "r"}
    monkeypatch.setattr(rc, "_con_cola", lambda: [NICHO])
    monkeypatch.setattr(rc, "estado", lambda n: {"en_curso": False, **hechos})
    monkeypatch.setattr(rc, "revisar", lambda n: hechos.update(fecha=horarios.ahora().date().isoformat()) or {"error": None, "adelantados": [], "clips": 0})
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: activas)
    assert not rc.falta()      # REVISION_COLA_MOTOR=0
    monkeypatch.setenv("REVISION_COLA_MOTOR", "1")
    monkeypatch.setenv("TURNO_APAGAR", "x")
    rc._detener.clear()
    rc.revisar_pendientes()
    assert rc.falta() and not hechos
    activas.clear()
    rc.pendientes_en_fondo()
    rc._de_noche.join(5)
    assert hechos and not rc.falta()
