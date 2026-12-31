"""CLIP-174: la función que enciende la máquina está abierta a internet; solo la contraseña correcta la mueve."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("boto3")
RAIZ = Path(__file__).resolve().parents[1]
CLAVE = "una clave de prueba 123"


@pytest.fixture
def f(monkeypatch, tmp_path):
    sys.path[:0] = [str(RAIZ), str(RAIZ / "legacy"), str(RAIZ / "legacy" / "backend")]
    from app.services import acceso
    monkeypatch.setattr(acceso, "ARCHIVO", tmp_path / "a.json")
    acceso.fijar("Ana", CLAVE)      # la huella real del panel: las dos partes tienen que entenderse
    huella = (tmp_path / "a.json").read_text(encoding="utf-8")
    spec = importlib.util.spec_from_file_location("encender_app", RAIZ / "infra" / "aws" / "funciones" / "encender" / "app.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for k, v in {"TABLA": "t", "PARAMETRO": "p", "INSTANCIA": "i-1"}.items():
        monkeypatch.setenv(k, v)
    m.encendidas, m.antes, m.params, m.n = [], "stopped", [{"Value": huella}], 0

    class Aws:
        def update_item(self, **k):
            m.n += 1
            return {"Attributes": {"intentos": {"N": str(m.n)}}}

        def get_parameters(self, **k):
            return {"Parameters": m.params}

        def start_instances(self, InstanceIds):
            if m.antes == "stopping":
                raise m.ClientError({"Error": {"Code": "IncorrectInstanceState"}}, "StartInstances")
            m.encendidas += InstanceIds
            return {"StartingInstances": [{"PreviousState": {"Name": m.antes}}]}
    monkeypatch.setattr(m, "_aws", lambda _s: Aws())
    m.pedir = lambda cuerpo, metodo="POST": m.handler(
        {"requestContext": {"http": {"method": metodo}}, "body": cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)}, None)
    return m


def test_enciende_con_la_contrasena(f):
    r = f.pedir({"usuario": " ana ", "clave": CLAVE})
    assert r["statusCode"] == 200 and f.encendidas == ["i-1"] and json.loads(r["body"])["ya_encendida"] is False
    f.antes = "running"
    assert json.loads(f.pedir({"usuario": "Ana", "clave": CLAVE})["body"])["ya_encendida"] is True


@pytest.mark.parametrize("cuerpo,codigo", [
    ({"usuario": "Ana", "clave": "otra"}, 401), ({"usuario": "otro", "clave": CLAVE}, 401), ({"usuario": "Ana"}, 400),
    ({"usuario": "Ana", "clave": ["x"]}, 400), ("no es json", 400), ("[]", 400), ("", 400), ("x" * 3000, 400)])
def test_no_enciende_con_otra_cosa(f, cuerpo, codigo):
    assert f.pedir(cuerpo)["statusCode"] == codigo and not f.encendidas


def test_limite_metodo_y_estados(f, capsys):
    assert f.pedir({"usuario": "Ana", "clave": CLAVE}, "GET")["statusCode"] == 405
    f.antes = "stopping"
    assert f.pedir({"usuario": "Ana", "clave": CLAVE})["statusCode"] == 409
    f.antes, f.params = "stopped", []
    assert f.pedir({"usuario": "Ana", "clave": CLAVE})["statusCode"] == 409 and not f.encendidas
    f.n = 5     # ni siquiera la correcta pasa el límite
    assert f.pedir({"usuario": "Ana", "clave": CLAVE})["statusCode"] == 429 and not f.encendidas
    assert CLAVE not in capsys.readouterr().out
