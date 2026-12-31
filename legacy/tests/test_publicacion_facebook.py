"""CLIP-101: publicación en Facebook Reels (Página del cliente). HTTP mockeado, sin red."""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

os.environ["PUBLICACION_MOTOR"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.publicacion import base, cola, cuentas, db, facebook, horarios, motor  # noqa: E402
from app.publicacion.base import vuelta  # noqa: E402
from app.publicacion.texto import metadatos_facebook, texto_facebook  # noqa: E402

Z = horarios.ZONA
NICHO = "tio_yolu"
PAGINA = "PAG1"
VIDEO = "VID9"
UPLOAD = f"https://rupload.facebook.com/video-upload/{facebook.VERSION}/{VIDEO}"
REELS = f"{facebook.API}/{PAGINA}/video_reels"
STATUS = f"{facebook.API}/{VIDEO}"
CUENTA = {"open_id": PAGINA, "access_token": "TOKEN_SECRETO"}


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
        ahora = t(9, 10)
    r = Reloj()
    for modulo in (horarios, cola, cuentas):
        monkeypatch.setattr(modulo, "ahora", lambda: r.ahora)
    return r


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "clip_c001_01.mp4"
    p.write_bytes(b"\x00" * 2048)
    return p


@pytest.fixture(autouse=True)
def rapido(monkeypatch):
    monkeypatch.setattr(facebook, "_dormir", lambda s: None)
    monkeypatch.setattr(facebook, "duracion_s", lambda ruta: 30.0)


def registro():
    eventos = []
    return eventos, lambda tipo, mensaje, detalle=None: eventos.append((tipo, mensaje, detalle))


def pub_de(texto="Yolu regala 500 soles #tioyolu"):
    return {"metadatos": json.dumps({"descripcion": texto}), "texto": texto}


def status(subida="complete", proceso="complete", publicacion="complete", video="ready", error_en=None):
    s = {"video_status": video, "uploading_phase": {"status": subida, "bytes_transferred": 2048 if subida == "complete" else 100},
         "processing_phase": {"status": proceso}, "publishing_phase": {"status": publicacion}}
    if error_en:
        s[error_en] = {"status": "error", "errors": [{"code": 1363008, "message": "Video demasiado corto"}]}
    return {"status": s, "id": VIDEO}


def mock_ok(rm, *estados):
    rm.post(REELS, [{"json": {"video_id": VIDEO, "upload_url": UPLOAD}}, {"json": {"success": True}}])
    rm.post(UPLOAD, json={"success": True})
    rm.get(STATUS, [{"json": e} for e in (estados or (status(),))])


# ── Texto ────────────────────────────────────────────────────

def test_texto_usa_el_de_tiktok_si_no_hay_copy_de_facebook():
    clip = {"publicacion": {"tiktok": {"descripcion": "Yolu y Matiwasi", "hashtags": ["#tioyolu", "#fyp"]}}}
    m = metadatos_facebook(clip)
    assert m == {"descripcion": "Yolu y Matiwasi #tioyolu #fyp"} and texto_facebook(m) == m["descripcion"]
    clip["publicacion"]["facebook_reels"] = {"descripcion": "Para Facebook", "hashtags": ["#reels"]}
    assert metadatos_facebook(clip)["descripcion"] == "Para Facebook #reels"
    assert metadatos_facebook({"texto_linea1": "Yolu", "texto_linea2": "regala"}) == {"descripcion": "Yolu / regala"}
    assert metadatos_facebook({}) is None


# ── Envío ────────────────────────────────────────────────────

def test_envio_completo(video, requests_mock):
    mock_ok(requests_mock, status(publicacion="in_progress", video="processing"), status())
    eventos, reg = registro()
    ids = []
    facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), ids.append, reg)

    assert ids == [VIDEO]
    hist = requests_mock.request_history
    assert "upload_phase=start" in hist[0].text
    subida = hist[1]
    assert subida.headers["file_size"] == "2048" and subida.headers["offset"] == "0"
    assert subida.headers["Authorization"] == "OAuth TOKEN_SECRETO"
    finish = parse_qs(hist[2].text)
    assert finish["upload_phase"] == ["finish"] and finish["video_state"] == ["PUBLISHED"]
    assert finish["description"] == ["Yolu regala 500 soles #tioyolu"]
    assert any(e[0] == "chunk" and e[2]["subida_completa"] for e in eventos)
    assert "TOKEN_SECRETO" not in json.dumps(eventos)


def test_duracion_fuera_de_rango_no_se_envia(video, requests_mock, monkeypatch):
    monkeypatch.setattr(facebook, "duracion_s", lambda ruta: 140.0)
    with pytest.raises(base.ErrorEnvio) as e:
        facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert e.value.tipo == base.ERROR and "140" in e.value.mensaje
    assert not requests_mock.request_history


@pytest.mark.parametrize("http, codigo, tipo", [
    (400, 190, base.RECONECTAR), (403, 200, base.RECONECTAR), (400, 368, base.PAUSAR),
    (400, 4, base.REINTENTABLE), (500, 1, base.REINTENTABLE), (400, 100, base.ERROR),
])
def test_errores_al_iniciar(video, requests_mock, http, codigo, tipo):
    requests_mock.post(REELS, status_code=http, json={"error": {"message": "x", "code": codigo}})
    with pytest.raises(base.ErrorEnvio) as e:
        facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert e.value.tipo == tipo


def test_subida_cortada_pero_completa_sigue_sin_reenviar(video, requests_mock):
    import requests as rq
    requests_mock.post(REELS, [{"json": {"video_id": VIDEO, "upload_url": UPLOAD}}, {"json": {"success": True}}])
    requests_mock.post(UPLOAD, exc=rq.ConnectionError("corte"))
    requests_mock.get(STATUS, [{"json": status(publicacion="not_started")}, {"json": status()}])
    facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert sum(1 for r in requests_mock.request_history if r.url.startswith(UPLOAD)) == 1


def test_subida_incompleta_vuelve_a_la_cola(video, requests_mock):
    import requests as rq
    requests_mock.post(REELS, json={"video_id": VIDEO, "upload_url": UPLOAD})
    requests_mock.post(UPLOAD, exc=rq.ConnectionError("corte"))
    requests_mock.get(STATUS, json=status(subida="in_progress", publicacion="not_started"))
    with pytest.raises(base.ErrorEnvio) as e:
        facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert e.value.tipo == base.REINTENTABLE and "100 de 2048" in e.value.mensaje


def test_finish_cortado_se_consulta_antes_de_repetir(video, requests_mock):
    import requests as rq
    requests_mock.post(REELS, [{"json": {"video_id": VIDEO, "upload_url": UPLOAD}},
                               {"exc": rq.ConnectionError("corte")}, {"json": {"success": True}}])
    requests_mock.post(UPLOAD, json={"success": True})
    requests_mock.get(STATUS, [{"json": status(publicacion="not_started")}, {"json": status()}])
    facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    finishes = [r for r in requests_mock.request_history if r.url.startswith(REELS) and "finish" in (r.text or "")]
    assert len(finishes) == 2                         # no había empezado a publicar: se repite una vez


def test_finish_cortado_pero_ya_publicando_no_se_repite(video, requests_mock):
    import requests as rq
    requests_mock.post(REELS, [{"json": {"video_id": VIDEO, "upload_url": UPLOAD}}, {"exc": rq.ConnectionError("x")}])
    requests_mock.post(UPLOAD, json={"success": True})
    requests_mock.get(STATUS, [{"json": status(publicacion="in_progress")}, {"json": status()}])
    facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert sum(1 for r in requests_mock.request_history if r.url.startswith(REELS) and "finish" in r.text) == 1


def test_rechazo_en_el_procesamiento_es_error(video, requests_mock):
    mock_ok(requests_mock, status(proceso="error", publicacion="not_started", video="error", error_en="processing_phase"))
    with pytest.raises(base.ErrorEnvio) as e:
        facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert e.value.tipo == base.ERROR and "demasiado corto" in e.value.mensaje


def test_publicacion_que_no_termina_queda_sin_confirmar(video, requests_mock, monkeypatch):
    monkeypatch.setattr(facebook, "SONDEO_MAX_S", 30)
    mock_ok(requests_mock, status(publicacion="in_progress"))
    with pytest.raises(base.ErrorEnvio) as e:
        facebook.PublicadorFacebook().enviar(video, CUENTA, pub_de(), lambda x: None, registro()[1])
    assert e.value.tipo == base.SIN_CONFIRMAR and "Meta Business Suite" in e.value.mensaje


# ── Motor y recuperación ─────────────────────────────────────

def cuenta_facebook(conn):
    return cuentas.conectar(conn, NICHO, "real", nombre="Yolu Clips",
                            tokens=facebook.tokens_de_pagina({"id": PAGINA, "access_token": "TOKEN_SECRETO"}),
                            plataforma="facebook")


def encolar(conn, video):
    return cola.encolar(conn, "20261009_100000", "clip_c001_01", NICHO, str(video), "Título", "Yolu #tioyolu",
                        plataforma="facebook", metadatos={"descripcion": "Yolu #tioyolu"})


def test_envio_real_por_el_motor(conn, reloj, video, requests_mock):
    cuenta_facebook(conn)
    pub = encolar(conn, video)
    mock_ok(requests_mock)
    reloj.ahora = t(9, 8, 1)
    motor.tick()
    final = cola.obtener(conn, pub["id"])
    assert final["estado"] == "en_bandeja" and final["publish_id"] == VIDEO and final["subida_completa"] == 1
    assert "publicado" in cola.eventos(conn, pub["id"])[-1]["mensaje"]


@pytest.mark.parametrize("estado_fb, esperado", [
    (status(), "en_bandeja"),
    (status(subida="in_progress", publicacion="not_started"), "en_cola"),
    (status(publicacion="in_progress"), "sin_confirmar"),
    (status(proceso="error", publicacion="not_started", error_en="processing_phase"), "error"),
])
def test_recuperacion(conn, reloj, video, requests_mock, estado_fb, esperado):
    cuenta_facebook(conn)
    pub = encolar(conn, video)
    cola.reclamar(conn, pub["id"], horarios.clave_slot(t(9, 8)), "x")
    conn.execute("UPDATE publicaciones SET proceso_pid = NULL, publish_id = ? WHERE id = ?", (VIDEO, pub["id"]))
    requests_mock.get(STATUS, json=estado_fb)
    motor.recuperar(conn)
    assert cola.obtener(conn, pub["id"])["estado"] == esperado


def test_token_de_pagina_no_se_renueva():
    assert facebook.necesita_renovar({"access_vence": None}) is False
    with pytest.raises(ValueError):
        facebook.renovar("x")


# ── OAuth y elección de Página ───────────────────────────────

@pytest.fixture
def cred(monkeypatch):
    monkeypatch.setattr(facebook, "credenciales", lambda: {"app_id": "APP", "app_secret": "S",
                                                           "redirect_uri": vuelta("facebook", {})})


def test_url_de_autorizacion(cred):
    q = parse_qs(urlparse(facebook.url_autorizacion("fb_abc")).query)
    assert q["client_id"] == ["APP"] and q["state"] == ["fb_abc"] and "pages_manage_posts" in q["scope"][0]


def test_url_de_autorizacion_login_para_empresas(monkeypatch):
    monkeypatch.setattr(facebook, "credenciales", lambda: {"app_id": "APP", "app_secret": "S", "config_id": "CFG",
                                                           "redirect_uri": vuelta("facebook", {})})
    q = parse_qs(urlparse(facebook.url_autorizacion("fb_abc")).query)
    assert q["config_id"] == ["CFG"] and "scope" not in q and q["response_type"] == ["code"]


def mock_oauth(rm, paginas):
    rm.get(f"{facebook.API}/oauth/access_token", [{"json": {"access_token": "CORTO"}}, {"json": {"access_token": "LARGO"}}])
    rm.get(f"{facebook.API}/me/accounts", json={"data": paginas})


def test_callback_con_una_pagina_conecta(conn, cred, requests_mock):
    from fastapi.testclient import TestClient
    from app.main import app
    mock_oauth(requests_mock, [{"id": PAGINA, "name": "Yolu Clips", "access_token": "PAT", "tasks": ["CREATE_CONTENT"]}])
    conn.execute("INSERT INTO oauth_estados (state, nicho, creado) VALUES ('fb_ok', ?, ?)",
                 (NICHO, horarios.iso(horarios.ahora())))
    client = TestClient(app)
    r = client.get("/publicaciones/cuentas/facebook/callback", params={"code": "C", "state": "fb_ok"},
                   follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith(f"/publicaciones/{NICHO}/facebook?conexion=ok")
    cuenta = cuentas.por_nicho(conn, NICHO, "facebook")
    assert cuenta["nombre"] == "Yolu Clips" and cuenta["open_id"] == PAGINA and cuenta["access_token"] == "PAT"
    canje = parse_qs(urlparse(requests_mock.request_history[1].url).query)
    assert canje["grant_type"] == ["fb_exchange_token"] and canje["fb_exchange_token"] == ["CORTO"]


def test_callback_con_varias_paginas_deja_elegir(conn, cred, requests_mock):
    from fastapi.testclient import TestClient
    from app.main import app
    mock_oauth(requests_mock, [{"id": "P1", "name": "Una", "access_token": "T1", "tasks": ["CREATE_CONTENT"]},
                               {"id": "P2", "name": "Otra", "access_token": "T2", "tasks": ["CREATE_CONTENT"]},
                               {"id": "P3", "name": "Solo análisis", "access_token": "T3", "tasks": ["ANALYZE"]}])
    conn.execute("INSERT INTO oauth_estados (state, nicho, creado) VALUES ('fb_ok', ?, ?)",
                 (NICHO, horarios.iso(horarios.ahora())))
    client = TestClient(app)
    r = client.get("/publicaciones/cuentas/facebook/callback", params={"code": "C", "state": "fb_ok"},
                   follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["conexion"] == ["elegir_pagina"] and cuentas.por_nicho(conn, NICHO, "facebook") is None
    clave = q["clave"][0]

    lista = client.get("/publicaciones/cuentas/facebook/paginas", params={"clave": clave}).json()
    assert lista == {"nicho": NICHO, "paginas": [{"id": "P1", "nombre": "Una"}, {"id": "P2", "nombre": "Otra"}]}
    assert client.post("/publicaciones/cuentas/facebook/elegir", json={"clave": clave, "pagina_id": "P9"}).status_code == 400
    r = client.post("/publicaciones/cuentas/facebook/elegir", json={"clave": clave, "pagina_id": "P2"})
    assert r.status_code == 200 and "access_token" not in r.json() and r.json()["nombre"] == "Otra"
    assert cuentas.por_nicho(conn, NICHO, "facebook")["access_token"] == "T2"
    assert client.get("/publicaciones/cuentas/facebook/paginas", params={"clave": clave}).status_code == 404


def test_callback_sin_paginas_avisa(conn, cred, requests_mock):
    from fastapi.testclient import TestClient
    from app.main import app
    mock_oauth(requests_mock, [])
    conn.execute("INSERT INTO oauth_estados (state, nicho, creado) VALUES ('fb_ok', ?, ?)",
                 (NICHO, horarios.iso(horarios.ahora())))
    r = TestClient(app).get("/publicaciones/cuentas/facebook/callback", params={"code": "C", "state": "fb_ok"},
                            follow_redirects=False)
    assert "conexion=error" in r.headers["location"] and "P%C3%A1gina" in r.headers["location"]


def test_aprobar_encola_tambien_en_facebook(conn, tmp_path):
    from app.services import review_actions
    (tmp_path / "pipeline_estado.json").write_text(json.dumps({"config": NICHO}), encoding="utf-8")
    clip = {"texto_linea1": "Yolu", "texto_linea2": "regala", "publicacion": {
        "tiktok": {"descripcion": "Yolu regala", "hashtags": ["#tioyolu"]}}}
    review_actions._encolar_publicacion(tmp_path, "clip_c001_01", clip)
    fb = cola.primero_en_cola(conn, NICHO, "facebook")
    assert json.loads(fb["metadatos"]) == {"descripcion": "Yolu regala #tioyolu"} and fb["texto"] == "Yolu regala #tioyolu"
