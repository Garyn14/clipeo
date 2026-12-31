"""CLIP-172: sin entrar no se ve ni se cambia nada."""
import json
import re
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from starlette.testclient import TestClient  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import puerta  # noqa: E402
from app.main import app  # noqa: E402
from app.services import acceso  # noqa: E402

CLAVE = "una clave de prueba 7"
NUBE = {"base_url": "https://panel.ejemplo.test", "client": ("203.0.113.9", 4000)}


@pytest.fixture(autouse=True)
def archivo(tmp_path, monkeypatch):
    monkeypatch.setattr(acceso, "ARCHIVO", tmp_path / "acceso.json")
    monkeypatch.setattr(acceso, "_cache", None)
    monkeypatch.setattr(acceso, "_fallos", [])
    monkeypatch.setitem(acceso._SCRYPT, "n", 2 ** 10)   # rápido en pruebas
    monkeypatch.delenv("PANEL_EXIGIR_ACCESO", raising=False)
    return tmp_path / "acceso.json"


def cliente(**k):      # sin `with`: no arranca los motores
    return TestClient(app, raise_server_exceptions=False, follow_redirects=False, **k)


def entrar(c, clave=CLAVE, usuario="gary"):
    return c.post("/acceso/entrar", json={"usuario": usuario, "clave": clave})


def rutas():
    """Todas las rutas del servidor, sacadas de la propia aplicación (también la documentación automática)."""
    vistas = [(m, re.sub(r"\{[^}]+\}", "x", p)) for p, ms in app.openapi()["paths"].items() for m in ms]
    return vistas + [("get", "/docs"), ("get", "/openapi.json"), ("get", "/redoc"), ("get", "/no-existe")]


def test_ninguna_ruta_responde_sin_sesion():
    acceso.fijar("gary", CLAVE)
    probadas = 0
    for c in (cliente(), cliente(**NUBE)):
        for metodo, ruta in rutas():
            if ruta in puerta.PUBLICAS:
                continue
            r = c.request(metodo.upper(), ruta)
            assert r.status_code == 401, (metodo, ruta, r.status_code)
            probadas += 1
    assert probadas > 100      # si la lista saliera vacía, esta prueba no probaría nada


def test_publicas_son_solo_las_necesarias():
    assert puerta.PUBLICAS == {"/health", "/acceso/estado", "/acceso/entrar"}


@pytest.mark.parametrize("ruta", ["//config", "/config/", "/health/../config", "/health/config", "/HEALTH", "/acceso/estado/x"])
def test_variantes_de_ruta_no_se_cuelan(ruta):
    acceso.fijar("gary", CLAVE)
    assert cliente().get("http://localhost" + ruta).status_code == 401


def test_entrar_usar_y_salir():
    acceso.fijar("Gary", CLAVE)
    c = cliente(**NUBE)
    r = entrar(c)
    assert r.status_code == 200
    galleta = r.headers["set-cookie"].lower()
    assert "httponly" in galleta and "samesite=lax" in galleta and "secure" in galleta
    assert c.get("/no-existe").status_code == 404                    # ya pasa la puerta
    assert c.get("/acceso/estado").json() == {"dentro": True, "configurado": True, "usuario": "Gary"}
    ficha = c.cookies[puerta.COOKIE]
    c.post("/acceso/salir")
    otra = cliente(**NUBE)
    assert otra.get("/no-existe", headers={"cookie": f"{puerta.COOKIE}={ficha}"}).status_code == 401   # cerrada de verdad


def test_en_la_pc_la_cookie_funciona_sin_https():
    acceso.fijar("gary", CLAVE)
    assert "secure" not in entrar(cliente()).headers["set-cookie"].lower()


@pytest.mark.parametrize("usuario,clave", [("gary", "otra clave cualquiera"), ("otro", CLAVE), ("", ""), ("gary", "")])
def test_datos_malos_no_entran_y_no_dicen_cual_falla(usuario, clave):
    acceso.fijar("gary", CLAVE)
    r = entrar(cliente(), clave, usuario)
    assert r.status_code == 401 and r.json()["detail"] == "El usuario o la contraseña no coinciden."


def test_muchos_intentos_se_frenan_y_luego_se_liberan(monkeypatch):
    acceso.fijar("gary", CLAVE)
    c = cliente()
    assert [entrar(c, "mala").status_code for _ in range(6)] == [401] * 5 + [429]
    assert entrar(c).status_code == 429                               # ni la buena, hasta que pase la espera
    ahora = time.time()
    monkeypatch.setattr(acceso.time, "time", lambda: ahora + 61)
    assert entrar(c).status_code == 200


def test_la_sesion_vence(monkeypatch):
    acceso.fijar("gary", CLAVE)
    ficha = acceso.entrar("gary", CLAVE)
    assert acceso.usuario_de(ficha) == "gary"
    ahora = time.time()
    monkeypatch.setattr(acceso.time, "time", lambda: ahora + acceso.DIAS_SESION * 86400 + 1)
    assert acceso.usuario_de(ficha) is None


def test_cambiar_la_clave_cierra_las_sesiones():
    acceso.fijar("gary", CLAVE)
    ficha = acceso.entrar("gary", CLAVE)
    acceso.fijar("gary", CLAVE + "!")
    assert acceso.usuario_de(ficha) is None and acceso.entrar("gary", CLAVE) is None


def test_el_archivo_no_guarda_la_clave_ni_la_ficha(archivo):
    acceso.fijar("gary", CLAVE)
    ficha = acceso.entrar("gary", CLAVE)
    texto = archivo.read_text(encoding="utf-8")
    assert CLAVE not in texto and ficha not in texto and len(json.loads(texto)["sesiones"]) == 1


@pytest.mark.parametrize("mala", ["corta", "aaaaaaaaaaaaaaa", ""])
def test_claves_debiles_no_se_aceptan(mala, archivo):
    with pytest.raises(ValueError):
        acceso.fijar("gary", mala)
    assert not archivo.exists()


# ── Sin contraseña elegida ──────────────────────────────────

def test_sin_clave_la_pc_sigue_como_siempre():
    assert cliente().get("/no-existe").status_code == 404
    assert cliente().get("/acceso/estado").json()["dentro"] is True


@pytest.mark.parametrize("extra", [
    {"client": ("192.168.1.20", 4000)},                                     # otra máquina de la casa
    {"base_url": "http://malo.test"},                                       # una página que apunta su nombre a la PC
    {"headers": {"x-forwarded-for": "203.0.113.9"}}, {"headers": {"via": "1.1 cloudfront"}},   # a través de un intermediario
])
def test_sin_clave_nadie_mas_entra(extra):
    assert cliente(**extra).get("/no-existe").status_code == 401


def test_en_el_servidor_sin_clave_no_entra_nadie(monkeypatch):
    monkeypatch.setenv("PANEL_EXIGIR_ACCESO", "1")
    assert cliente().get("/no-existe").status_code == 401
    assert cliente().get("/acceso/estado").json() == {"dentro": False, "configurado": False, "usuario": None}
    assert entrar(cliente()).status_code == 409


def test_archivo_danado_cierra_en_vez_de_abrir(archivo):
    for texto in ("{", "{}", "[]"):
        archivo.write_text(texto, encoding="utf-8")
        assert cliente().get("/no-existe").status_code == 503


# ── Otras páginas ───────────────────────────────────────────

def test_otra_pagina_no_puede_pedir_cambios():
    acceso.fijar("gary", CLAVE)
    c = cliente()
    entrar(c)
    assert c.post("/no-existe", headers={"origin": "https://malo.test"}).status_code == 403
    assert c.post("/no-existe", headers={"origin": "null"}).status_code == 403
    assert c.post("/no-existe", headers={"origin": "http://localhost:5173"}).status_code == 404
    assert c.post("/no-existe").status_code == 404                    # un programa, sin Origin


def test_el_panel_puede_leer_el_rechazo():
    """El 401 lleva las cabeceras CORS: sin ellas el navegador mostraría un error de red en vez de la entrada."""
    acceso.fijar("gary", CLAVE)
    r = cliente().get("/config", headers={"origin": "http://localhost:5173"})
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert r.headers["access-control-allow-credentials"] == "true"
    assert "access-control-allow-origin" not in cliente().get("/config", headers={"origin": "https://malo.test"}).headers


@pytest.mark.parametrize("red", ["youtube", "facebook"])
def test_la_vuelta_de_conectar_una_cuenta_pasa_con_sesion(red):
    """Google y Meta devuelven al navegador al panel: SameSite=Lax deja viajar la cookie y la puerta la acepta."""
    acceso.fijar("gary", CLAVE)
    ruta = f"/publicaciones/cuentas/{red}/callback?error=access_denied"
    c = cliente()
    assert c.get(ruta).status_code == 401
    entrar(c)
    r = c.get(ruta, headers={"sec-fetch-site": "cross-site", "referer": "https://accounts.google.com/"})
    assert r.status_code == 303 and r.headers["location"].startswith("http://localhost:5173")


# ── El comando ──────────────────────────────────────────────

def test_comando_para_elegir_la_clave(monkeypatch, capsys, archivo):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from herramientas import acceso as comando
    monkeypatch.setattr("builtins.input", lambda _: "gary")
    claves = iter([CLAVE, "distinta", "corta", "corta", CLAVE, CLAVE])
    monkeypatch.setattr(comando.getpass, "getpass", lambda _: next(claves))
    assert comando.main() == 1 and not archivo.exists()      # no coinciden
    assert comando.main() == 1 and not archivo.exists()      # muy corta
    assert comando.main() == 0 and acceso.entrar("gary", CLAVE)
    assert CLAVE not in capsys.readouterr().out
