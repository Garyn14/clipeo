"""CLIP-118: aviso de directo en vivo desde AWS — Lambda clipeo-vigia, acción "directos" de clipeo-api y la
sincronización desde el vigilante de la PC. AWS simulado con moto; TikTok simulado. Sin red ni cuenta real."""

import io
import json
import os
import sys
import types
from datetime import timedelta
from pathlib import Path

import boto3
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "legacy" / "backend"))
sys.path.insert(0, str(RAIZ / "legacy"))
sys.path.insert(0, str(RAIZ / "infra" / "aws" / "funciones"))
os.environ["PUBLICACION_MOTOR"] = "0"

from moto import mock_aws  # noqa: E402

from app.publicacion import remoto_aws  # noqa: E402
from app.publicacion.remoto import RemotoNoDisponible  # noqa: E402
from clipeo_nube import almacen, api, vigia  # noqa: E402

REGION = "us-east-2"
YOLU = {"nicho": "tio_yolu", "plataforma": "tiktok", "usuario": "elmatiwasi1"}
OTRO = {"nicho": "tio_yolu", "plataforma": "tiktok", "usuario": "yolu_originals"}


@pytest.fixture
def aws(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_SESSION_TOKEN": "test",
                 "AWS_DEFAULT_REGION": REGION, "AWS_REGION": REGION,
                 "CLIPEO_ALERTAS_ARN": "arn:aws:sns:us-east-2:123456789012:clipeo-alertas"}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        almacen.reiniciar_clientes()
        monkeypatch.setattr(vigia, "PAUSA_S", 0)
        enviados = []
        monkeypatch.setattr(vigia, "_publicar", lambda asunto, texto: enviados.append(
            {"asunto": asunto, "texto": texto}))
        yield enviados
        almacen.reiniciar_clientes()


def tiktok(monkeypatch, estados: dict):
    """estados: usuario → True / False / None (no concluyente)."""
    monkeypatch.setitem(vigia.CHEQUEOS, "tiktok", lambda usuario: estados.get(usuario))


def registrar(objetivos, latido_hace_min: float = 60):
    """Lo que manda la PC, con el último latido hace N minutos."""
    api.handler({"accion": "directos", "objetivos": objetivos})
    datos = almacen.leer_json(almacen.PARAM_OBJETIVOS)
    datos["latido"] = almacen.iso(almacen.ahora() - timedelta(minutes=latido_hace_min))
    almacen.guardar_json(almacen.PARAM_OBJETIVOS, datos)


@pytest.fixture(autouse=True)
def todos_en_la_pc(monkeypatch):
    monkeypatch.setattr(api, "dueno_de", lambda nicho: "pc")      # CLIP-180: aquí no hay tabla


# ── clipeo-api: acción "directos" ────────────────────────────

def test_api_guarda_objetivos_limpios_y_latido(aws):
    r = api.handler({"accion": "directos", "objetivos": [
        YOLU, {**YOLU, "usuario": "@ElMatiwasi1"}, {"plataforma": "tiktok", "usuario": ""}, OTRO]})
    assert r == {"ok": True, "objetivos": 2}
    datos = almacen.leer_json(almacen.PARAM_OBJETIVOS)
    assert [o["usuario"] for o in datos["objetivos"]] == ["elmatiwasi1", "yolu_originals"]
    assert vigia.pc_encendida(datos["latido"]) is True


# ── clipeo-vigia ─────────────────────────────────────────────

def test_avisa_una_sola_vez_por_directo(aws, monkeypatch):
    correos = aws
    registrar([YOLU, OTRO])
    estados = {"elmatiwasi1": False, "yolu_originals": False}
    tiktok(monkeypatch, estados)
    assert vigia.handler()["avisos"] == []

    estados["elmatiwasi1"] = True
    assert vigia.handler()["avisos"] == ["tiktok:elmatiwasi1"]
    (correo,) = correos
    assert "@elmatiwasi1" in correo["asunto"] and correo["asunto"].isascii() and len(correo["asunto"]) <= 100
    assert "EN VIVO" in correo["texto"] and "tio_yolu" in correo["texto"]

    assert vigia.handler()["avisos"] == []      # sigue en vivo: no repite
    estados["elmatiwasi1"] = False
    vigia.handler()
    estados["elmatiwasi1"] = True
    assert vigia.handler()["avisos"] == ["tiktok:elmatiwasi1"]   # directo nuevo: avisa otra vez
    assert len(correos) == 2


def test_no_concluyente_nunca_cuenta_como_no_en_vivo(aws, monkeypatch):
    correos = aws
    registrar([YOLU])
    estados = {"elmatiwasi1": True}
    tiktok(monkeypatch, estados)
    vigia.handler()
    estados["elmatiwasi1"] = None               # bloqueo o error a mitad del directo
    vigia.handler()
    estados["elmatiwasi1"] = True
    assert vigia.handler()["avisos"] == []      # sin falso "terminó y volvió a empezar"
    assert len(correos) == 1
    assert almacen.leer_json(almacen.PARAM_ESTADO) == {"tiktok:elmatiwasi1": True}


def test_con_la_pc_encendida_no_avisa_ni_despues(aws, monkeypatch):
    correos = aws
    registrar([YOLU], latido_hace_min=5)        # la PC está prendida: su vigilante graba
    tiktok(monkeypatch, {"elmatiwasi1": True})
    r = vigia.handler()
    assert r["pc_encendida"] is True and r["avisos"] == []
    registrar([YOLU], latido_hace_min=60)       # la PC se apagó con el mismo directo en curso
    assert vigia.handler()["avisos"] == []      # ya se conocía: no avisa
    assert correos == []


def test_sin_objetivos_no_hace_nada(aws, monkeypatch):
    tiktok(monkeypatch, {})
    assert vigia.handler() == {"ok": True, "revisadas": 0, "pc_encendida": False, "detalle": [], "avisos": []}


def test_plataforma_sin_chequeo_es_no_concluyente(aws):
    correos = aws
    registrar([{"nicho": "x", "plataforma": "kick", "usuario": "alguien"}])
    assert vigia.handler()["detalle"] == [{"cuenta": "kick:alguien", "en_vivo": None}]
    assert correos == []


def test_publicar_va_al_tema_de_alertas(monkeypatch):
    llamadas = []
    monkeypatch.setenv("CLIPEO_ALERTAS_ARN", "arn:tema")
    monkeypatch.setattr(almacen, "cliente", lambda servicio: types.SimpleNamespace(
        publish=lambda **kw: llamadas.append((servicio, kw))))
    vigia._publicar("Asunto", "Texto")
    assert llamadas == [("sns", {"TopicArn": "arn:tema", "Subject": "Asunto", "Message": "Texto"})]


def test_en_vivo_tiktok_lee_la_api_live(monkeypatch):
    respuesta = {}

    class Resp:
        def __init__(self, datos):
            self._datos = datos

        def json(self):
            return self._datos

    def get(url, **kw):
        assert kw["impersonate"] == "chrome" and kw["params"]["uniqueId"] == "u"
        if isinstance(respuesta["r"], Exception):
            raise respuesta["r"]
        return Resp(respuesta["r"])

    falso = types.ModuleType("curl_cffi")   # el CI no instala curl_cffi
    falso.requests = types.SimpleNamespace(get=get)
    monkeypatch.setitem(sys.modules, "curl_cffi", falso)
    for datos, esperado in [({"data": {"liveRoom": {"status": 2}}}, True),
                            ({"data": {"user": {"status": 4}}}, False),
                            ({"data": {}}, None), ({}, None), (TimeoutError("red"), None)]:
        respuesta["r"] = datos
        assert vigia.en_vivo_tiktok("u") is esperado


# ── PC: vigilante → AWS ──────────────────────────────────────

class ClienteFalso:
    def __init__(self, respuesta=None, falla=None):
        self.llamadas, self.respuesta, self.falla = [], respuesta, falla

    def invoke(self, FunctionName, InvocationType, Payload):
        if self.falla:
            raise self.falla
        self.llamadas.append((FunctionName, json.loads(Payload)))
        return {"Payload": io.BytesIO(json.dumps(self.respuesta).encode())}


def test_pc_manda_los_objetivos_a_clipeo_api():
    cliente = ClienteFalso({"ok": True, "objetivos": 1})
    assert remoto_aws.sincronizar_directos([YOLU], cliente) == 1
    assert cliente.llamadas == [("clipeo-api", {"accion": "directos", "objetivos": [YOLU]})]


def test_pc_sin_aws_es_remoto_no_disponible():
    with pytest.raises(RemotoNoDisponible):
        remoto_aws.sincronizar_directos([YOLU], ClienteFalso(falla=ConnectionError("sin red")))


def test_vigilante_sincroniza_segun_la_opcion(monkeypatch):
    from app.directos import vigilante

    monkeypatch.setattr(vigilante.directos, "cuentas_activas",
                        lambda: [("tio_yolu", {"plataforma": "tiktok", "usuario": "elmatiwasi1", "activo": True})])
    enviados = []
    monkeypatch.setattr(remoto_aws, "sincronizar_directos", lambda objetivos, config=None: enviados.append(objetivos) or 1)

    monkeypatch.setenv("DIRECTOS_AVISO_NUBE", "0")
    assert vigilante.sincronizar_nube() is None and enviados == []

    monkeypatch.setenv("DIRECTOS_AVISO_NUBE", "1")
    assert vigilante.sincronizar_nube() == "aviso en la nube: 1 cuenta(s) vigiladas"
    assert enviados == [[YOLU]]

    def sin_red(objetivos, config=None):
        raise RemotoNoDisponible("AWS no respondió (ConnectionError)")
    monkeypatch.setattr(remoto_aws, "sincronizar_directos", sin_red)
    assert "sin conexión" in vigilante.sincronizar_nube()


# ── clipeo-api: acción "alerta" (CLIP-120) ───────────────────

def test_api_alerta_publica_con_asunto_ascii(aws, monkeypatch):
    enviados = []
    monkeypatch.setattr(almacen, "avisar", lambda asunto, texto: enviados.append((asunto, texto)) or True)
    r = api.handler({"accion": "alerta", "asunto": "Clipeo: Claude Code sin sesión ⚠️", "texto": "x" * 5000})
    assert r == {"ok": True}
    asunto, texto = enviados[0]
    assert asunto == "Clipeo: Claude Code sin sesion" and len(texto) == 4000
