"""CLIP-127: temas del momento — los marca el juez, entran al inicio de la cola y la prioridad vence a los 4 días."""

import json
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

os.environ["PUBLICACION_MOTOR"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from agentes import juez  # noqa: E402
from app.publicacion import cola, cuentas, db, delegada, horarios, motor, remoto_simulado  # noqa: E402
from app.services import review_actions  # noqa: E402
from investigacion import comun, medir_publicados  # noqa: E402

SESION, NICHO = "directo_tio_yolu_yordy.picn_20261214_220552_c001", "tio_yolu"


# ── El juez ──────────────────────────────────────────────────

@pytest.mark.parametrize("nombre, meta, esperado", [
    (SESION, None, date(2026, 12, 14)),
    ("directo_tio_yolu_somos.la.1_20261226_141956", None, date(2026, 12, 26)),
    ("20261222_propio_x", {"upload_date": "20261210"}, date(2026, 12, 10)),   # manda el video, no la carpeta
    ("20261222_propio_x", {"upload_date": None, "timestamp": 1797028917.0}, date(2026, 12, 11)),
    ("20261222_propio_x", {"title": "sin fecha"}, None),
    ("20261222_propio_x", {"upload_date": "ayer"}, None),
])
def test_fecha_en_que_se_grabo(tmp_path, nombre, meta, esperado):
    d = tmp_path / nombre
    d.mkdir()
    if meta is not None:
        (d / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    assert juez.fecha_grabacion(d) == esperado


def test_solo_se_pregunta_en_videos_recientes():
    grabado = date(2026, 12, 14)
    bloque = juez.bloque_momento(grabado, date(2026, 12, 21))
    assert "2026-12-14" in bloque and "2026-12-21" in bloque and "del_momento" in bloque
    assert juez.bloque_momento(grabado, date(2026, 12, 22)) == ""
    assert juez.bloque_momento(None, date(2026, 12, 22)) == ""


@pytest.mark.parametrize("valor, esperado", [
    ("robo de 100.000 soles", "robo de 100.000 soles"), ("  Navidad \n", "Navidad"), (None, None), ("null", None),
    ("Ninguno.", None), ("", None), (True, None), (["x"], None),
])
def test_tema_limpio(valor, esperado):
    assert juez._tema(valor) == esperado


class ClienteFalso:
    def __init__(self, temas):
        self.temas, self.messages = temas, self

    def create(self, **kw):
        self.system = kw["system"]
        from types import SimpleNamespace
        texto = json.dumps({"candidatos": [
            {"n": n, "tipo": "x", "publicar": True, "fuerza": 6, "linea1": "a", "linea2": "b", "del_momento": t}
            for n, t in enumerate(self.temas, 1)]})
        return SimpleNamespace(content=[SimpleNamespace(text=texto)])


def _juzgar(tmp_path, monkeypatch, sesion):
    memoria = tmp_path / "investigacion" / NICHO / "referencias.yaml"
    memoria.parent.mkdir(parents=True)
    memoria.write_text("tipos_que_funcionan: []\n", encoding="utf-8")
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    cliente = ClienteFalso(["robo en curso", None])
    monkeypatch.setattr(juez, "get_client", lambda: cliente)
    d = tmp_path / sesion
    d.mkdir()
    rangos = [{"inicio": "00:00", "fin": "00:30", "conservar": True}, {"inicio": "01:00", "fin": "01:30", "conservar": True}]
    juez.run_juez(rangos, transcripcion="[00:05] hola\n[01:05] hola", config={"meta": {"id": NICHO}},
                  session_dir=d, chunk_dir=d)
    return cliente, json.loads((d / "juez.json").read_text(encoding="utf-8"))["decisiones"]


def test_el_juez_marca_el_tema_y_viaja_en_el_clip(tmp_path, monkeypatch):
    hoy = datetime.now().strftime("%Y%m%d")
    cliente, decisiones = _juzgar(tmp_path, monkeypatch, f"directo_tio_yolu_x_{hoy}_101010_c001")
    assert "TEMAS DEL MOMENTO" in cliente.system
    assert [x["del_momento"] for x in decisiones] == ["robo en curso", None]
    assert [x["publicar"] for x in decisiones] == [True, True]
    assert juez.bloque_juez(decisiones[0])["del_momento"] == "robo en curso"


def test_en_un_video_viejo_no_se_marca_nada(tmp_path, monkeypatch):
    cliente, decisiones = _juzgar(tmp_path, monkeypatch, "directo_tio_yolu_x_20200101_101010_c001")
    assert "TEMAS DEL MOMENTO" not in cliente.system
    assert [x["del_momento"] for x in decisiones] == [None, None]


# ── La cola ──────────────────────────────────────────────────

@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pub.db")
    c = db.conectar()
    yield c
    c.close()


@pytest.fixture
def reloj(monkeypatch):
    class Reloj:
        ahora = datetime(2026, 12, 15, 9, 0, tzinfo=horarios.ZONA)
    r = Reloj()
    for modulo in (horarios, cola, cuentas, remoto_simulado):
        monkeypatch.setattr(modulo, "ahora", lambda: r.ahora)
    return r


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "clip.mp4"
    p.write_bytes(b"\x00" * 1024)
    return p


def encolar(conn, video, clip, plataforma="tiktok", primero=False):
    cola.encolar(conn, SESION, clip, NICHO, str(video), clip, plataforma=plataforma)
    if primero:
        cola.priorizar_clip(conn, SESION, clip, True)


def orden(conn, plataforma="tiktok"):
    return [p["clip_id"] for p in cola.en_fila(conn, NICHO, plataforma)]


def test_van_primero_en_el_orden_en_que_se_aprobaron(conn, reloj, video):
    for clip in "abc":
        encolar(conn, video, clip)
    for clip in "XYZ":
        encolar(conn, video, clip, primero=True)
    encolar(conn, video, "d")
    assert orden(conn) == list("XYZabcd")
    assert len({p["orden"] for p in cola.en_fila(conn, NICHO, "tiktok")}) == 7


def test_en_todas_las_plataformas_y_solo_en_las_de_ese_clip(conn, reloj, video):
    for plataforma in db.PLATAFORMAS:
        encolar(conn, video, "a", plataforma)
        encolar(conn, video, "X", plataforma)
    assert len(cola.priorizar_clip(conn, SESION, "X", True)) == 3
    assert all(orden(conn, p) == ["X", "a"] for p in db.PLATAFORMAS)
    assert cola.priorizar_clip(conn, SESION, "X", True) == []   # repetirlo no cambia nada


def test_al_quitarla_vuelve_a_su_lugar(conn, reloj, video):
    for clip in "aXb":
        encolar(conn, video, clip)
    cola.priorizar_clip(conn, SESION, "X", True)
    encolar(conn, video, "c")
    assert orden(conn) == list("Xabc")
    cola.priorizar_clip(conn, SESION, "X", False)
    assert orden(conn) == list("aXbc")


def test_vence_a_los_4_dias(conn, reloj, video):
    encolar(conn, video, "a")
    encolar(conn, video, "X", primero=True)
    encolar(conn, video, "b")
    inicio = reloj.ahora
    assert cola.vencer_prioridades(conn, inicio + timedelta(days=3, hours=23)) == 0
    assert orden(conn) == list("Xab")
    reloj.ahora = inicio + timedelta(days=4)
    motor.tick()   # el motor lo hace en cada revisión
    assert orden(conn) == list("aXb")
    assert "pasaron 4 días" in cola.eventos(conn, cola.en_fila(conn, NICHO, "tiktok")[1]["id"])[-1]["mensaje"]


def test_si_se_edita_y_se_aprueba_de_nuevo_no_conserva_la_prioridad(conn, reloj, video):
    encolar(conn, video, "a")
    encolar(conn, video, "X", primero=True)
    cola.cancelar_por_clip(conn, SESION, "X", "editado")
    encolar(conn, video, "X")
    assert orden(conn) == list("aX")
    assert cola.en_fila(conn, NICHO, "tiktok")[1]["prioridad_hasta"] is None


def test_una_base_anterior_se_actualiza_sola(tmp_path, monkeypatch, video, reloj):
    import sqlite3
    ruta = tmp_path / "vieja.db"
    monkeypatch.setattr(db, "DB_PATH", ruta)
    c = db.conectar()
    encolar(c, video, "a")
    c.execute("ALTER TABLE publicaciones DROP COLUMN prioridad_hasta")
    c.execute("ALTER TABLE publicaciones DROP COLUMN orden_normal")
    c.close()
    assert medir_publicados.con_prioridad(NICHO, ruta) == set()
    db._inicializadas.discard(str(ruta))
    c = db.conectar()
    encolar(c, video, "X", primero=True)
    assert orden(c) == list("Xa")
    c.close()
    assert sqlite3.connect(ruta).execute("SELECT COUNT(*) FROM publicaciones").fetchone() == (2,)


def test_en_el_remoto_se_reprograma_y_lo_firme_no_se_mueve(conn, reloj, video, monkeypatch):
    monkeypatch.setenv("PUBLICACION_REMOTO", "simulado")
    monkeypatch.setenv("PUBLICACION_SIMULADO_DEMORA", "0")
    c = cuentas.conectar(conn, NICHO, "simulado", nombre="prueba")
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    for clip in "abc":
        encolar(conn, video, clip)
    motor.tick()
    antes = {p["clip_id"]: p["remoto_hora"] for p in cola.en_fila(conn, NICHO, "tiktok")}
    reloj.ahora = datetime.fromisoformat(antes["a"]) - timedelta(minutes=5)   # "a" está por salir
    encolar(conn, video, "X", primero=True)
    motor.tick()
    despues = {p["clip_id"]: p["remoto_hora"] for p in cola.en_fila(conn, NICHO, "tiktok")}
    assert despues["a"] == antes["a"]
    assert despues["a"] < despues["X"] < despues["b"] < despues["c"]
    assert len(set(despues.values())) == 4


# ── Aprobar desde la Revisión ────────────────────────────────

@pytest.fixture
def aprobar(conn, reloj, video, tmp_path, monkeypatch):
    """Aprueba por la API un clip con el tema que marcó el juez; antes ya hay otro en la cola."""
    from app.main import app
    monkeypatch.setattr(comun, "RAIZ", tmp_path)
    monkeypatch.setattr(review_actions, "STREAM_DATA", tmp_path / "stream")
    monkeypatch.setattr(motor, "sincronizar_en_fondo", lambda: None)
    sesion = tmp_path / "stream" / SESION
    (sesion / "clips").mkdir(parents=True)
    (sesion / "contenido_chunks").mkdir()
    (sesion / "pipeline_estado.json").write_text(json.dumps({"config": NICHO}), encoding="utf-8")
    (sesion / "clips" / "clip_c001_01.json").write_text("{}", encoding="utf-8")
    encolar(conn, video, "a")

    def _aprobar(tema, cuerpo):
        (sesion / "contenido_chunks" / "c001.json").write_text(json.dumps({"contenido": [
            {"clip_id": "clip_c001_01", "publicar": True, "texto_linea1": "uno", "texto_linea2": "dos",
             "juez": {"tipo": "x", "del_momento": tema}}]}), encoding="utf-8")
        cliente = TestClient(app)
        r = cliente.post(f"/sessions/{SESION}/clips/clip_c001_01/approve", json=cuerpo) if cuerpo is not None \
            else cliente.post(f"/sessions/{SESION}/clips/clip_c001_01/approve")
        assert r.status_code == 200, r.text
        return cliente, r.json()
    return _aprobar


@pytest.mark.parametrize("tema, cuerpo, primero", [
    ("robo", None, True),                  # sin decir nada, manda lo que marcó el juez
    ("robo", {"primero": False}, False),   # el operador lo desmarca
    (None, {"primero": True}, True),       # o lo marca él
    (None, {"primero": False}, False),
    (None, None, False),
])
def test_aprobar(conn, aprobar, tema, cuerpo, primero):
    aprobar(tema, cuerpo)
    assert orden(conn) == (["clip_c001_01", "a"] if primero else ["a", "clip_c001_01"])
    assert bool(orden(conn, "youtube") and cola.en_fila(conn, NICHO, "youtube")[0]["prioridad_hasta"]) is primero
    ultima = json.loads((comun.carpeta_nicho(NICHO) / "correcciones.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert ultima.get("primero", False) is primero


def test_poner_y_quitar_desde_publicaciones(conn, aprobar):
    cliente, _ = aprobar(None, {"primero": False})
    pub = cola.en_fila(conn, NICHO, "tiktok")[1]
    r = cliente.post(f"/publicaciones/{pub['id']}/prioridad", json={"activa": True})
    assert r.status_code == 200 and r.json()["prioridad_hasta"]
    assert orden(conn)[0] == "clip_c001_01"
    assert cliente.post(f"/publicaciones/{pub['id']}/prioridad", json={"activa": False}).json()["prioridad_hasta"] is None
    assert orden(conn)[0] == "a"
    cola.quitar(conn, pub["id"])
    assert cliente.post(f"/publicaciones/{pub['id']}/prioridad", json={"activa": True}).status_code == 409
    assert cliente.post("/publicaciones/9999/prioridad", json={"activa": True}).status_code == 404


# ── Medición ─────────────────────────────────────────────────

def test_se_sabe_que_salio_primero(conn, reloj, video, tmp_path):
    encolar(conn, video, "X", primero=True)
    encolar(conn, video, "a")
    conn.execute("UPDATE publicaciones SET estado = 'en_bandeja'")
    assert medir_publicados.con_prioridad(NICHO, tmp_path / "pub.db") == {("tiktok", f"{SESION}/X")}


def test_compara_vistas_cerca_de_las_48_horas():
    def f(clave, edad, vistas, **k):
        return {"plataforma": "tiktok", "clave": clave, "edad_dias": edad, "vistas": vistas, **k}
    filas = [f("X", 0.5, 10, primero=True), f("X", 2.1, 900, primero=True), f("X", 3.9, 5000, primero=True),
             f("a", 1.5, 100), f("b", 2.5, 300), f("c", 9, 99999), {**f("y", 2, 5), "plataforma": "youtube"}]
    assert medir_publicados.comparar_prioridad(filas) == {
        "tiktok": {"primeros": 1, "mediana_primeros": 900, "resto": 2, "mediana_resto": 200}}
