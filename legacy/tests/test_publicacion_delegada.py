"""CLIP-108: publicación delegada — modo por cuenta (local/remoto), estado 'encargada' y remoto simulado."""

import os
import sys
from datetime import datetime
from pathlib import Path

import pytest

os.environ["PUBLICACION_MOTOR"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.publicacion import (  # noqa: E402
    cola, cuentas, db, delegada, horarios, motor, remoto, remoto_simulado,
)

Z = horarios.ZONA
NICHO = "zapatillas_peru"


def t(dia: int, h: int, m: int = 0) -> datetime:
    return datetime(2026, 10, dia, h, m, tzinfo=Z)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pub.db")
    c = db.conectar()
    yield c
    c.close()


@pytest.fixture
def reloj(monkeypatch):
    class Reloj:
        ahora = t(9, 9, 0)
    r = Reloj()
    for modulo in (horarios, cola, cuentas, remoto_simulado):
        monkeypatch.setattr(modulo, "ahora", lambda: r.ahora)
    return r


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    monkeypatch.setenv("PUBLICACION_SIMULADO_DEMORA", "0")
    monkeypatch.setenv("PUBLICACION_SIMULAR_FALLA", "")
    monkeypatch.setenv("PUBLICACION_REMOTO", "simulado")
    monkeypatch.setattr(motor, "sincronizar_en_fondo", lambda: None)   # en los tests se sincroniza a mano


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "clip.mp4"
    p.write_bytes(b"\x00" * 1024)
    return p


def encolar(conn, video, clip_id, nicho=NICHO):
    return cola.encolar(conn, "20261009_100000", clip_id, nicho, str(video), "Título")


def cuenta_remota(conn, nicho=NICHO):
    c = cuentas.conectar(conn, nicho, "simulado", nombre="prueba")
    return delegada.cambiar_ejecucion(conn, c["id"], "remoto")


def remoto_fila(conn, encargo_id):
    return conn.execute("SELECT * FROM remoto_simulado WHERE id = ?", (encargo_id,)).fetchone()


# ── Modo por cuenta ──────────────────────────────────────────

def test_las_cuentas_arrancan_en_local(conn):
    c = cuentas.conectar(conn, NICHO, "simulado")
    assert c["ejecucion"] == "local"
    assert cuentas.publica(c)["ejecucion"] == "local"


def test_sin_servicio_remoto_no_se_puede_pasar_a_remoto(conn, monkeypatch):
    monkeypatch.setenv("PUBLICACION_REMOTO", "")
    c = cuentas.conectar(conn, NICHO, "simulado")
    with pytest.raises(delegada.CambioNoPosible):
        delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    assert cuentas.obtener(conn, c["id"])["ejecucion"] == "local"


def test_el_remoto_simulado_no_acepta_cuentas_reales(conn):
    c = cuentas.conectar(conn, NICHO, "real", tokens={"access_token": "x"})
    with pytest.raises(delegada.CambioNoPosible, match="solo acepta cuentas simuladas"):
        delegada.cambiar_ejecucion(conn, c["id"], "remoto")


def test_ejecucion_invalida(conn):
    c = cuentas.conectar(conn, NICHO, "simulado")
    with pytest.raises(ValueError):
        cuentas.cambiar_ejecucion(conn, c["id"], "nube")


# ── Encargar y publicar desde el remoto ──────────────────────

def test_todo_lo_encolado_se_encarga_con_la_hora_estimada(conn, reloj, video):
    cuenta_remota(conn)
    a, b = encolar(conn, video, "c1"), encolar(conn, video, "c2")
    esperado = horarios.estimar(reloj.ahora, "8,12,16,20", set(), None, 2)
    motor.tick()
    pa, pb = cola.obtener(conn, a["id"]), cola.obtener(conn, b["id"])
    assert pa["estado"] == pb["estado"] == "encargada"
    assert pa["remoto_hora"] == horarios.iso(esperado[0][0])
    assert pb["remoto_hora"] == horarios.iso(esperado[1][0])
    assert pa["remoto_pendiente"] == 1 and pa["remoto_version"] == 1
    assert remoto_fila(conn, pa["remoto_id"])["estado"] == "programado"


def test_a_su_hora_el_remoto_publica_y_la_pc_trae_el_resultado(conn, reloj, video):
    cuenta_remota(conn)
    a, b = encolar(conn, video, "c1"), encolar(conn, video, "c2")
    motor.tick()
    hora_a = cola.obtener(conn, a["id"])["remoto_hora"]
    reloj.ahora = datetime.fromisoformat(hora_a)
    motor.tick()
    pa = cola.obtener(conn, a["id"])
    assert pa["estado"] == "en_bandeja" and pa["remoto_pendiente"] == 0
    assert pa["publish_id"].startswith("sim_")
    assert pa["remoto_id"]   # queda la marca: se publicó desde el remoto
    assert any("(remoto)" in e["mensaje"] for e in cola.eventos(conn, a["id"]))
    assert cola.obtener(conn, b["id"])["estado"] == "encargada"


def test_migracion_progresiva_las_cuentas_locales_siguen_publicando(conn, reloj, video):
    cuenta_remota(conn)
    cuentas.conectar(conn, "franco_vidal", "simulado")   # sigue en local
    r = encolar(conn, video, "c1")
    loc = encolar(conn, video, "c9", nicho="franco_vidal")
    reloj.ahora = t(9, 8, 5)
    motor.tick()
    assert cola.obtener(conn, loc["id"])["estado"] == "en_bandeja"   # lo envió la PC
    assert cola.obtener(conn, loc["id"])["remoto_id"] is None
    assert cola.obtener(conn, r["id"])["estado"] == "encargada"      # lo encargó al remoto


def test_enviar_ahora_no_aplica_a_una_cuenta_remota(conn, reloj, video):
    cuenta_remota(conn)
    encolar(conn, video, "c1")
    with pytest.raises(motor.EnvioNoPosible, match="modo remoto"):
        motor.enviar_ahora(NICHO)


# ── Cambios después de encargar ──────────────────────────────

def test_quitar_lo_encargado_lo_cancela_en_el_remoto(conn, reloj, video):
    cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    motor.tick()
    rid = cola.obtener(conn, a["id"])["remoto_id"]
    cola.quitar(conn, a["id"])
    motor.sincronizar_remoto()
    pa = cola.obtener(conn, a["id"])
    assert pa["estado"] == "cancelado" and pa["remoto_pendiente"] == 0
    assert remoto_fila(conn, rid)["estado"] == "cancelado"


def test_descartar_el_clip_lo_cancela_en_el_remoto(conn, reloj, video):
    cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    motor.tick()
    rid = cola.obtener(conn, a["id"])["remoto_id"]
    assert cola.cancelar_por_clip(conn, "20261009_100000", "c1", "descartado") is True
    motor.tick()
    assert remoto_fila(conn, rid)["estado"] == "cancelado"


def test_reordenar_reprograma_sin_duplicar(conn, reloj, video):
    reloj.ahora = t(9, 7, 0)   # los dos salen después del margen firme (8:00 y 12:00)
    cuenta_remota(conn)
    a, b = encolar(conn, video, "c1"), encolar(conn, video, "c2")
    motor.tick()
    antes = {p: cola.obtener(conn, p)["remoto_hora"] for p in (a["id"], b["id"])}
    cola.mover(conn, b["id"], "arriba")
    motor.tick()
    pa, pb = cola.obtener(conn, a["id"]), cola.obtener(conn, b["id"])
    assert pb["remoto_hora"] == antes[a["id"]] and pa["remoto_hora"] == antes[b["id"]]
    assert pa["remoto_version"] == pb["remoto_version"] == 2
    assert conn.execute("SELECT COUNT(*) FROM remoto_simulado").fetchone()[0] == 2


def test_si_ya_salio_lo_quitado_igual_queda_como_publicado(conn, reloj, video):
    """Nunca se pierde lo publicado: si el remoto lo envió antes de cancelarlo, el resultado se aplica."""
    cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    motor.tick()
    reloj.ahora = datetime.fromisoformat(cola.obtener(conn, a["id"])["remoto_hora"])
    remoto.ejecutor().procesar_vencidos(reloj.ahora)    # el remoto lo publicó (la PC aún no se enteró)
    cola.quitar(conn, a["id"])
    motor.tick()
    assert cola.obtener(conn, a["id"])["estado"] == "en_bandeja"


# ── Volver a local ───────────────────────────────────────────

def test_volver_a_local_devuelve_lo_encargado_a_la_cola_y_la_pc_lo_envia(conn, reloj, video):
    c = cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    motor.tick()
    rid = cola.obtener(conn, a["id"])["remoto_id"]
    delegada.cambiar_ejecucion(conn, c["id"], "local")
    pa = cola.obtener(conn, a["id"])
    assert pa["estado"] == "en_cola" and pa["remoto_pendiente"] == 0 and pa["remoto_id"] is None
    assert remoto_fila(conn, rid)["estado"] == "cancelado"
    reloj.ahora = t(9, 12, 5)
    motor.tick()
    assert cola.obtener(conn, a["id"])["estado"] == "en_bandeja"


# ── No duplicar nunca ────────────────────────────────────────

def test_si_el_encargo_se_corta_se_reintenta_con_el_mismo_id(conn, reloj, video, monkeypatch):
    cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    original = remoto_simulado.EjecutorSimulado.encargar

    def cortado(self, encargo):
        original(self, encargo)
        raise remoto.RemotoNoDisponible("se cortó la red tras enviar")
    monkeypatch.setattr(remoto_simulado.EjecutorSimulado, "encargar", cortado)
    motor.tick()
    pa = cola.obtener(conn, a["id"])
    assert pa["estado"] == "en_cola" and pa["remoto_pendiente"] == 1
    monkeypatch.setattr(remoto_simulado.EjecutorSimulado, "encargar", original)
    motor.tick()
    assert cola.obtener(conn, a["id"])["remoto_id"] == pa["remoto_id"]
    assert conn.execute("SELECT COUNT(*) FROM remoto_simulado").fetchone()[0] == 1


def test_lo_encargado_nunca_lo_envia_la_pc(conn, reloj, video):
    cuenta_remota(conn)
    encolar(conn, video, "c1")
    motor.tick()
    assert cola.primero_en_cola(conn, NICHO) is None


# ── Fallas del remoto ────────────────────────────────────────

def test_falla_reintentable_vuelve_a_la_cola_y_se_encarga_de_nuevo(conn, reloj, video, monkeypatch):
    cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    motor.tick()
    primero = cola.obtener(conn, a["id"])
    monkeypatch.setenv("PUBLICACION_SIMULAR_FALLA", "red")
    reloj.ahora = datetime.fromisoformat(primero["remoto_hora"])
    motor.tick()
    pa = cola.obtener(conn, a["id"])
    assert pa["intentos"] == 1
    assert pa["estado"] == "encargada" and pa["remoto_id"] != primero["remoto_id"]   # nuevo encargo


def test_token_invalido_pide_reconectar_la_cuenta(conn, reloj, video, monkeypatch):
    c = cuenta_remota(conn)
    a = encolar(conn, video, "c1")
    motor.tick()
    monkeypatch.setenv("PUBLICACION_SIMULAR_FALLA", "token")
    reloj.ahora = datetime.fromisoformat(cola.obtener(conn, a["id"])["remoto_hora"])
    motor.tick()
    assert cuentas.obtener(conn, c["id"])["estado"] == "requiere_reconexion"
    pa = cola.obtener(conn, a["id"])
    assert pa["estado"] == "en_cola" and pa["intentos"] == 0


# ── API ──────────────────────────────────────────────────────

def test_api_cambia_la_ejecucion_y_muestra_la_hora_de_lo_encargado(conn, reloj, video, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    c = cuentas.conectar(conn, NICHO, "simulado")
    cliente = TestClient(app)
    r = cliente.post(f"/publicaciones/cuentas/{c['id']}/ejecucion", json={"ejecucion": "remoto"})
    assert r.status_code == 200 and r.json()["ejecucion"] == "remoto"
    a = encolar(conn, video, "c1")
    motor.tick()
    fila = next(p for p in cliente.get("/publicaciones", params={"plataforma": "tiktok"}).json()
                if p["id"] == a["id"])
    assert fila["estado"] == "encargada"
    assert fila["sale_aprox"] == cola.obtener(conn, a["id"])["remoto_hora"]

    monkeypatch.setenv("PUBLICACION_REMOTO", "")
    c2 = cuentas.conectar(conn, "franco_vidal", "simulado")
    r = cliente.post(f"/publicaciones/cuentas/{c2['id']}/ejecucion", json={"ejecucion": "remoto"})
    assert r.status_code == 409
