"""CLIP-156: grabación de directos en AWS (vigía → grabador → S3) y descarga en la PC. AWS simulado con moto; TikTok y el
reloj simulados. Sin red ni cuenta real."""

import io
import json
import os
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import boto3
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "legacy" / "backend"))
sys.path.insert(0, str(RAIZ / "legacy"))
sys.path.insert(0, str(RAIZ / "infra" / "aws" / "funciones"))
os.environ["PUBLICACION_MOTOR"] = "0"
os.environ["DIRECTOS_MOTOR"] = "0"

from moto import mock_aws  # noqa: E402

from app.directos import nube, vigilante  # noqa: E402
from captura import directos, unir_flv  # noqa: E402
from clipeo_nube import almacen, api, directos_nube as d, grabador, vigia  # noqa: E402

REGION = "us-east-2"
YOLU = {"nicho": "tio_yolu", "plataforma": "tiktok", "usuario": "elmatiwasi1"}
CUENTA = ("tiktok", "elmatiwasi1")
CAPTURA = "directo_tio_yolu_elmatiwasi1_20261226_150000"


@pytest.fixture
def aws(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_SESSION_TOKEN": "test",
                 "AWS_DEFAULT_REGION": REGION, "AWS_REGION": REGION, "CLIPEO_TABLA": "clipeo-encargos",
                 "CLIPEO_BUCKET": "clipeo-videos-test", "CLIPEO_GRABADOR": "clipeo-grabador", "CLIPEO_VIGIA_LATIDO_MIN": "7"}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        almacen.reiniciar_clientes()
        boto3.client("dynamodb", region_name=REGION).create_table(
            TableName="clipeo-encargos", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}])
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket="clipeo-videos-test", CreateBucketConfiguration={"LocationConstraint": REGION})

        class Mundo:
            lanzadas, correos = [], []
            falla_lambda = False

        m = Mundo()
        m.lanzadas, m.correos = [], []
        real = almacen.cliente

        class LambdaFalsa:
            def invoke(self, FunctionName, InvocationType, Payload):
                if m.falla_lambda:
                    raise RuntimeError("sin permiso")
                assert (FunctionName, InvocationType) == ("clipeo-grabador", "Event")
                m.lanzadas.append(json.loads(Payload))
        monkeypatch.setattr(almacen, "cliente", lambda s: LambdaFalsa() if s == "lambda" else real(s))
        monkeypatch.setattr(vigia, "PAUSA_S", 0)
        monkeypatch.setattr(vigia, "_publicar", lambda asunto, texto: m.correos.append((asunto, texto)))
        monkeypatch.setattr(almacen, "avisar", lambda asunto, texto: m.correos.append((asunto, texto)) or True)
        yield m
        almacen.reiniciar_clientes()


def registrar(modo="auto", latido_hace_min=60, **limites):
    api.handler({"accion": "directos", "objetivos": [YOLU], "config": {"modo": modo, **limites}})
    datos = almacen.leer_json(almacen.PARAM_OBJETIVOS)
    datos["latido"] = almacen.iso(almacen.ahora() - timedelta(minutes=latido_hace_min))
    almacen.guardar_json(almacen.PARAM_OBJETIVOS, datos)


def en_vivo(monkeypatch, valor=True):
    monkeypatch.setitem(vigia.CHEQUEOS, "tiktok", lambda usuario: valor)


# ── vigía: quién graba ───────────────────────────────────────

def test_con_la_pc_apagada_la_nube_graba_una_sola_vez(aws, monkeypatch):
    registrar()
    en_vivo(monkeypatch)
    assert vigia.handler()["detalle"][0]["nube"] == "si"
    vigia.handler()   # sigue en vivo y ya se graba: no lanza otra ni repite el correo
    (evento,) = aws.lanzadas
    assert evento["parte"] == 1 and evento["usuario"] == "elmatiwasi1"
    assert d.validar_captura(evento["captura"]).startswith("directo_tio_yolu_elmatiwasi1_")
    (correo,) = aws.correos
    assert "la nube lo graba" in correo[0] and correo[0].isascii()


@pytest.mark.parametrize("modo, latido, graba", [
    ("auto", 60, True), ("auto", 1, False), ("pc", 60, False), ("nube", 1, True), ("nube", 60, True)])
def test_el_selector_decide(aws, monkeypatch, modo, latido, graba):
    registrar(modo, latido)
    en_vivo(monkeypatch)
    vigia.handler()
    assert bool(aws.lanzadas) is graba


def test_una_pc_sin_actualizar_no_activa_la_grabacion(aws, monkeypatch):
    api.handler({"accion": "directos", "objetivos": [YOLU]})
    en_vivo(monkeypatch)
    monkeypatch.setattr(vigia, "pc_encendida", lambda latido: False)
    assert vigia.handler()["avisos"] == ["tiktok:elmatiwasi1"]
    assert aws.lanzadas == [] and "prende la PC" in aws.correos[0][0]


def test_si_el_grabador_muere_el_vigia_lo_retoma(aws, monkeypatch):
    registrar()
    en_vivo(monkeypatch)
    vigia.handler()
    almacen.actualizar(d.clave_turno(*CUENTA), {"vence": almacen.iso(almacen.ahora() - timedelta(seconds=1))})
    vigia.handler()
    assert len(aws.lanzadas) == 2


def test_pc_apagada_a_mitad_del_directo_pasa_a_la_nube(aws, monkeypatch):
    registrar(latido_hace_min=1)
    en_vivo(monkeypatch)
    vigia.handler()
    assert aws.lanzadas == []
    registrar(latido_hace_min=10)
    vigia.handler()
    assert len(aws.lanzadas) == 1


def test_limite_diario_avisa_y_no_graba(aws, monkeypatch):
    registrar(dia_h=2)
    d.sumar_consumo(*CUENTA, 7200, 0)
    en_vivo(monkeypatch)
    vigia.handler()
    assert aws.lanzadas == []
    assert "límite diario" in aws.correos[0][1] and "prende la PC" in aws.correos[0][0]


def test_si_no_se_puede_lanzar_suelta_el_turno_y_avisa(aws, monkeypatch):
    registrar()
    en_vivo(monkeypatch)
    aws.falla_lambda = True
    vigia.handler()
    assert "prende la PC" in aws.correos[0][0]
    aws.falla_lambda = False
    vigia.handler()
    assert len(aws.lanzadas) == 1


# ── límites ──────────────────────────────────────────────────

def test_cada_limite_y_el_consumo_del_panel(aws):
    config = d.configuracion({"config": {"modo": "auto", "dia_h": 2, "mes_h": 20, "total_h": 150, "total_gb": 80}})
    assert d.limite_alcanzado(*CUENTA, config) is None
    d.sumar_consumo(*CUENTA, 3600, 500_000_000)
    d.sumar_consumo("tiktok", "otra", 3600, 500_000_000)
    assert d.limite_alcanzado(*CUENTA, {**config, "dia_h": 1}) == "dia_h"
    assert d.limite_alcanzado(*CUENTA, {**config, "mes_h": 1}) == "mes_h"
    assert d.limite_alcanzado(*CUENTA, {**config, "total_h": 2}) == "total_h"
    assert d.limite_alcanzado(*CUENTA, {**config, "total_gb": 1}) == "total_gb"
    assert d.limite_alcanzado(*CUENTA, config) is None   # la otra cuenta no le quita horas
    r = d.consumo([YOLU])
    assert r["total_h"] == 2 and r["total_gb"] == 1 and r["cuentas"]["tiktok:elmatiwasi1"] == {"dia_h": 1, "mes_h": 1}


def test_el_dia_del_limite_es_el_de_lima():
    from datetime import datetime, timezone
    claves = d.claves_consumo(*CUENTA, datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc))   # 22:00 del 31 en Lima
    assert claves["dia"].endswith("2026-12-31") and claves["total"].endswith("2026-12")


# ── grabador ─────────────────────────────────────────────────

class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.t += s


class Flujo:
    """Un FLV que entrega un bloque por segundo del reloj simulado."""
    def __init__(self, reloj, bloques, paso=1.0):
        self.reloj, self.bloques, self.paso = reloj, list(bloques), paso

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read1(self, _):
        self.reloj.t += self.paso
        if not self.bloques:
            return b""
        b = self.bloques.pop(0)
        if isinstance(b, Exception):
            raise b
        return b


CALIDADES = {"hd": {"main": {"flv": "https://x/hd.flv", "sdk_params": '{"VCodec":"h264","vbitrate":1800000}'}}}


def preparar(monkeypatch, salas, flujos, fin=800, modo="auto", parte=1, **limites):
    registrar(modo, **limites)
    assert d.tomar_turno(*CUENTA, CAPTURA)
    reloj = Reloj()
    salas, flujos = iter(salas), iter(flujos)
    monkeypatch.setattr(grabador, "consultar_sala", lambda u: next(salas))
    monkeypatch.setattr(grabador, "abrir", lambda url: Flujo(reloj, next(flujos)))
    p = grabador.Parte({**YOLU, "captura": CAPTURA, "parte": parte}, fin, reloj, reloj.dormir)
    return p, reloj


def test_graba_hasta_que_termina_el_directo(aws, monkeypatch):
    p, _ = preparar(monkeypatch, [(2, CALIDADES), (4, {})], [[b"ab"] * 300])
    d.guardar_estado(CAPTURA, {**YOLU, "estado": "grabando", "inicio": almacen.iso(almacen.ahora())})
    assert p.correr() == "fin"
    grabador.cerrar(p, "fin")
    archivos = d.archivos(CAPTURA)
    assert [a["nombre"] for a in archivos] == ["t001_01/0001.flv", "t001_01/0002.flv", "t001_01/0003.flv"]
    assert sum(a["bytes"] for a in archivos) == 600
    (cap,) = d.capturas()
    assert cap["estado"] == "terminado" and cap["captura"] == CAPTURA
    assert not d.turno_vigente(almacen.leer(d.clave_turno(*CUENTA)))
    assert 0.07 < d.consumo([YOLU])["total_h"] < 0.1   # ~5 min
    assert "termino la grabacion" in aws.correos[-1][0]


def test_antes_de_acabar_lanza_la_parte_siguiente_y_se_solapan(aws, monkeypatch):
    p, reloj = preparar(monkeypatch, [(2, CALIDADES)], [[b"x"] * 2000], fin=800)
    assert p.correr() == "relevo"
    (sig,) = aws.lanzadas
    assert sig["parte"] == 2 and sig["captura"] == CAPTURA
    assert p.relevo and reloj.t >= 800
    # el solape no se cuenta dos veces: lo contado llega hasta el momento del relevo
    assert almacen.leer(d.claves_consumo(*CUENTA)["dia"])["segundos"] == 800 - grabador.SOLAPE_S


def test_un_corte_con_el_directo_en_vivo_abre_otra_toma(aws, monkeypatch):
    p, _ = preparar(monkeypatch, [(2, CALIDADES), (2, CALIDADES), (4, {})], [[b"a", OSError("corte")], [b"b"]])
    assert p.correr() == "fin"
    assert [a["nombre"] for a in d.archivos(CAPTURA)] == ["t001_01/0001.flv", "t001_02/0001.flv"]


def test_sin_respuesta_de_tiktok_se_rinde_y_queda_como_error(aws, monkeypatch):
    p, _ = preparar(monkeypatch, [(None, {})] * 9, [])
    assert p.correr() == "sin_respuesta"
    grabador.cerrar(p, "sin_respuesta")
    assert d.leer_estado(CAPTURA)["estado"] == "error"


def test_para_al_llegar_al_limite(aws, monkeypatch):
    p, reloj = preparar(monkeypatch, [(2, CALIDADES)], [[b"x"] * 2000], dia_h=0.1)   # 6 min
    assert p.correr() == "dia_h"
    assert 360 <= reloj.t <= 360 + grabador.LATIDO_S + 1


def test_solo_pc_detiene_lo_que_se_esta_grabando(aws, monkeypatch):
    p, _ = preparar(monkeypatch, [(2, CALIDADES)], [[b"x"] * 2000])
    registrar("pc")
    assert p.correr() == "modo"


def test_si_pierde_el_turno_para_sin_cerrar_la_captura_ajena(aws, monkeypatch):
    p, _ = preparar(monkeypatch, [(2, CALIDADES)], [[b"x"] * 2000])
    almacen.actualizar(d.clave_turno(*CUENTA), {"captura": "directo_otra_20261226_160000"})
    assert p.correr() == "turno"


def test_handler_completo_guarda_el_estado(aws, monkeypatch):
    registrar()
    d.tomar_turno(*CUENTA, CAPTURA)
    monkeypatch.setattr(grabador, "consultar_sala", lambda u: (4, {}))
    r = grabador.handler({**YOLU, "captura": CAPTURA, "parte": 1})
    assert r["motivo"] == "fin" and d.leer_estado(CAPTURA)["estado"] == "terminado"
    with pytest.raises(ValueError):
        grabador.handler({**YOLU, "captura": "../videos/x"})


def test_elige_h264_sin_pasarse_del_bitrate():
    def q(url, codec, bitrate):
        return {"main": {"flv": url, "sdk_params": json.dumps({"VCodec": codec, "vbitrate": bitrate})}}
    calidades = {"origin": q("https://x/o", "h264", 6_000_000), "uhd": q("https://x/u", "h265", 2_000_000),
                 "hd": q("https://x/h", "h264", 1_800_000), "sd": q("https://x/s", "h264", 800_000),
                 "ao": q("https://x/a", "h264", 0)}
    assert grabador.elegir_url(calidades) == "https://x/h"
    assert grabador.elegir_url({"origin": calidades["origin"]}) == "https://x/o"
    assert grabador.elegir_url({"ao": calidades["ao"]}) is None
    assert grabador.elegir_url({"hd": {"main": {"flv": "file:///etc/passwd"}}}) is None


# ── API para la PC ───────────────────────────────────────────

def test_api_dice_que_hay_y_no_borra_lo_que_se_graba(aws):
    registrar()
    d.tomar_turno(*CUENTA, CAPTURA)
    d.guardar_estado(CAPTURA, {**YOLU, "estado": "grabando", "inicio": almacen.iso(almacen.ahora())})
    d.guardar_pedazo(CAPTURA, 1, 1, 1, b"abc")
    r = api.handler({"accion": "directos_nube"})
    assert r["activas"] == ["tiktok:elmatiwasi1"] and r["capturas"][0]["estado"] == "grabando"
    assert api.handler({"accion": "directos_nube", "capturas": False})["capturas"] == []
    assert api.handler({"accion": "directo_borrar", "captura": CAPTURA})["error"] == "grabando"

    d.soltar_turno(*CUENTA, CAPTURA)   # murió sin cerrar: se puede descargar igual
    assert api.handler({"accion": "directos_nube"})["capturas"][0]["estado"] == "interrumpido"
    (archivo,) = api.handler({"accion": "directo_archivos", "captura": CAPTURA})["archivos"]
    assert archivo["bytes"] == 3 and archivo["url"].startswith("https://")
    boto3.client("s3", region_name=REGION).put_object(Bucket="clipeo-videos-test", Key="videos/otro.mp4", Body=b"x")
    assert api.handler({"accion": "directo_borrar", "captura": CAPTURA}) == {"ok": True, "borrados": 2}
    assert d.capturas() == [] and almacen.video_existe("otro")


@pytest.mark.parametrize("malo", ["", "../videos", "videos/x", "directo_x", None, CAPTURA + "/../otra"])
def test_no_acepta_nombres_que_no_son_capturas(aws, malo):
    for accion in ("directo_borrar", "directo_archivos"):
        with pytest.raises(ValueError):
            api.handler({"accion": accion, "captura": malo})


# ── unir FLV ─────────────────────────────────────────────────

CONF_V, CONF_A = b"\x17\x00\0\0\0sps", b"\xaf\x00aac"


def flv(ruta: Path, desde: int, hasta: int, conf=CONF_V, sal=b"", cola=b"") -> Path:
    """Video a 25 fps con un cuadro clave por segundo y audio; el contenido depende de la hora."""
    datos = unir_flv.CABECERA + unir_flv._etiqueta(9, 0, conf) + unir_flv._etiqueta(8, 0, CONF_A)
    for ms in range(desde, hasta, 40):
        clave = ms % 1000 == 0
        marca = str(ms).encode() + sal
        datos += unir_flv._etiqueta(9, ms, (b"\x17" if clave else b"\x27") + b"\x01\0\0\0" + marca)
        datos += unir_flv._etiqueta(8, ms, b"\xaf\x01" + marca)
    ruta.write_bytes(datos + cola)
    return ruta


def cuadros(ruta):
    return [(ms, datos[5:]) for tipo, ms, datos in unir_flv.leer_etiquetas(ruta)
            if tipo == 9 and not unir_flv.es_configuracion(tipo, datos)]


def test_une_el_solape_sin_repetir_ni_perder(tmp_path):
    a, b = flv(tmp_path / "a", 5_000_000, 5_020_000), flv(tmp_path / "b", 5_012_000, 5_030_000)
    (t,) = unir_flv.unir([a, b], tmp_path, 60_000)
    assert [int(x) for _, x in cuadros(t["ruta"])] == list(range(5_000_000, 5_030_000, 40))
    assert [ms for ms, _ in cuadros(t["ruta"])] == list(range(0, 30_000, 40))
    assert t["inicio_ms"] == 0 and t["fin_ms"] == 29_960


def test_reloj_reiniciado_se_pega_sin_descartar(tmp_path):
    a, b = flv(tmp_path / "a", 0, 100_000), flv(tmp_path / "b", 0, 10_000, sal=b"-otra")
    (t,) = unir_flv.unir([a, b], tmp_path, 600_000)
    assert len(cuadros(t["ruta"])) == (100_000 + 10_000) // 40
    tiempos = [ms for ms, _ in cuadros(t["ruta"])]
    assert tiempos == sorted(set(tiempos))


def test_solape_sin_cuadro_identico_corta_por_la_hora(tmp_path):
    a, b = flv(tmp_path / "a", 0, 20_000), flv(tmp_path / "b", 12_000, 30_000, sal=b"-otro-servidor")
    (t,) = unir_flv.unir([a, b], tmp_path, 600_000)
    assert [ms for ms, _ in cuadros(t["ruta"])] == list(range(0, 30_000, 40))


def test_hueco_toma_contenida_y_etiqueta_cortada(tmp_path):
    a = flv(tmp_path / "a", 0, 10_000, cola=b"\x09\x00\xff\xff")   # se cortó a media escritura
    dentro, hueco = flv(tmp_path / "b", 5_000, 8_000), flv(tmp_path / "c", 15_000, 20_000)
    vacia = tmp_path / "d"
    vacia.write_bytes(b"")
    (t,) = unir_flv.unir([a, dentro, vacia, hueco], tmp_path, 600_000)
    assert [ms for ms, _ in cuadros(t["ruta"])] == list(range(0, 15_000, 40))


def test_corta_en_trozos_y_no_al_cambiar_la_resolucion(tmp_path):
    a = flv(tmp_path / "a", 0, 25_000)
    trozos = unir_flv.unir([a], tmp_path, 10_000)
    assert [t["inicio_ms"] for t in trozos] == [0, 10_000, 20_000]
    assert all(cuadros(t["ruta"])[0][0] == 0 for t in trozos)
    assert sum(len(cuadros(t["ruta"])) for t in trozos) == 625
    b = flv(tmp_path / "b", 0, 5_000, conf=b"\x17\x00\0\0\0otra")
    (t,) = unir_flv.unir([a, b], tmp_path, 600_000)   # CLIP-161: antes abría un trozo por cambio
    assert [x["inicio_ms"] for x in t["tramos"]] == [0, 25_000]
    assert len(cuadros(t["ruta"])) == 750
    configs = [datos for tipo, _, datos in unir_flv.leer_etiquetas(t["ruta"])
               if tipo == 9 and unir_flv.es_configuracion(tipo, datos)]
    assert configs == [CONF_V, b"\x17\x00\0\0\0otra"]


def test_medida_comun_la_mayor_de_la_proporcion_que_mas_dura():
    medidas = {b"a": (320, 640), b"b": (640, 1280), b"giro": (1920, 1080), b"impar": (433, 865)}
    tramos = [{"config": b"a", "inicio_ms": 0}, {"config": b"b", "inicio_ms": 9_000},
              {"config": b"giro", "inicio_ms": 10_000}]
    assert unir_flv.medida_comun(tramos, 12_000, medidas) == (640, 1280)
    assert unir_flv.medida_comun(tramos, 60_000, medidas) == (1920, 1080)
    assert unir_flv.medida_comun([{"config": b"impar", "inicio_ms": 0}], 1_000, medidas) == (432, 864)


def test_hora_de_mas_de_24_bits(tmp_path):
    a = flv(tmp_path / "a", 20_000_000, 20_002_000)
    assert cuadros(a)[0][0] == 20_000_000


# ── PC: descarga ─────────────────────────────────────────────

@pytest.fixture
def pc(aws, tmp_path, monkeypatch):
    """La PC habla con la Lambda de verdad (en memoria) y baja de S3 simulado."""
    stream = tmp_path / "stream_data"
    stream.mkdir()
    monkeypatch.setattr(nube, "STREAM_DATA", stream)
    monkeypatch.setattr(vigilante, "STREAM_DATA", stream)
    monkeypatch.setattr(nube.directos, "leer", lambda nicho: {"cuentas": []})
    monkeypatch.setattr(nube, "_llamar", lambda accion, **datos: api.handler({"accion": accion, **datos}))
    nube._detener.clear()
    nube._estado.update(capturas=[], activas=[], errores={}, consumo=None, error=None)

    class Resp:
        status_code = 200

        def __init__(self, url):
            clave = url.split("amazonaws.com/")[1].split("?")[0]
            self.datos = boto3.client("s3", region_name=REGION).get_object(
                Bucket="clipeo-videos-test", Key=clave)["Body"].read()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_content(self, n):
            yield self.datos
    bajadas = []
    monkeypatch.setattr(nube.requests, "get", lambda url, **kw: bajadas.append(url) or Resp(url))
    monkeypatch.setattr(nube, "_a_mp4", lambda f, m: m.write_bytes(f.read_bytes()))
    monkeypatch.setattr(nube, "_duracion", lambda r: max(ms for _, ms, _ in unir_flv.leer_etiquetas(r)) / 1000)
    return stream, bajadas


def subir_directo(tmp_path, estado="terminado"):
    registrar()
    for i, (desde, hasta) in enumerate([(0, 20_000), (12_000, 40_000)], 1):
        datos = flv(tmp_path / f"p{i}", desde, hasta).read_bytes()
        mitad = len(datos) // 2   # dos pedazos por toma, partidos en cualquier byte
        d.guardar_pedazo(CAPTURA, i, 1, 1, datos[:mitad])
        d.guardar_pedazo(CAPTURA, i, 1, 2, datos[mitad:])
    d.guardar_estado(CAPTURA, {**YOLU, "estado": estado, "motivo": "el directo terminó",
                               "inicio": "2026-12-26T20:00:00+00:00", "fin": "2026-12-26T20:00:40+00:00"})


def test_descarga_une_y_recien_despues_borra_en_aws(pc, tmp_path):
    stream, _ = pc
    subir_directo(tmp_path)
    nube.consultar()
    assert nube.traer_pendientes() == 1
    (cap,) = directos.capturas(stream)
    assert cap["origen"] == "nube" and cap["estado"] == "terminado" and cap["nicho"] == "tio_yolu"
    (trozo,) = cap["trozos"]
    assert len(cuadros(stream / CAPTURA / trozo["archivo"])) == 1000   # 40 s sin repetir
    from datetime import datetime
    assert datetime.fromisoformat(cap["inicio"]).astimezone() == datetime.fromisoformat("2026-12-26T20:00:00+00:00")
    assert d.capturas() == [] and not (stream / "_nube" / CAPTURA).exists()
    assert nube.estado()["pendientes"] == []


def test_si_falla_la_union_no_borra_nada_y_no_vuelve_a_bajar(pc, tmp_path, monkeypatch):
    stream, bajadas = pc
    subir_directo(tmp_path)
    nube.consultar()
    buena = nube._duracion
    monkeypatch.setattr(nube, "_duracion", lambda r: 1.0)
    assert nube.traer_pendientes() == 0
    assert "duración" in nube.estado()["pendientes"][0]["error"]
    assert len(d.archivos(CAPTURA)) == 4 and directos.capturas(stream) == []
    monkeypatch.setattr(nube, "_duracion", buena)
    assert nube.traer_pendientes() == 1
    assert len(bajadas) == 4   # los pedazos ya estaban completos


def test_descarga_incompleta_no_borra(pc, tmp_path, monkeypatch):
    subir_directo(tmp_path)
    nube.consultar()
    real = nube.requests.get

    def cortada(url, **kw):
        r = real(url, **kw)
        r.datos = r.datos[:-1]
        return r
    monkeypatch.setattr(nube.requests, "get", cortada)
    assert nube.traer_pendientes() == 0 and len(d.archivos(CAPTURA)) == 4


def test_si_solo_falto_borrar_en_aws_no_repite_la_captura(pc, tmp_path, monkeypatch):
    stream, _ = pc
    subir_directo(tmp_path)
    nube.consultar()
    borrar = nube._borrar_en_aws

    def falla(nombre):
        raise ConnectionError("sin red")
    monkeypatch.setattr(nube, "_borrar_en_aws", falla)
    assert nube.traer_pendientes() == 0
    monkeypatch.setattr(nube, "_borrar_en_aws", borrar)
    assert nube.traer_pendientes() == 0
    assert len(directos.capturas(stream)) == 1 and d.capturas() == []


def test_no_baja_lo_que_se_esta_grabando_ni_pisa_una_captura_local(pc, tmp_path):
    stream, bajadas = pc
    subir_directo(tmp_path, estado="grabando")
    d.tomar_turno(*CUENTA, CAPTURA)
    nube.consultar()
    nube.traer_pendientes()
    assert bajadas == []
    d.soltar_turno(*CUENTA, CAPTURA)
    directos.escribir_json(stream / CAPTURA / directos.ARCHIVO_ESTADO, {**YOLU, "estado": "terminado"})
    nube.consultar()
    nube.traer_pendientes()
    assert len(d.archivos(CAPTURA)) == 4
    assert "otra captura" in nube.estado()["pendientes"][0]["error"]


# ── CLIP-161: directo que cambia de resolución (con ffmpeg de verdad) ─

def _video(ruta: Path, medida: str, tono: int, formato=()) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s={medida}:r=25:d=4",
                    "-f", "lavfi", "-i", f"sine=f={tono}:d=4:r=44100", "-c:v", "libx264", "-preset", "ultrafast",
                    "-g", "25", "-bf", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", *formato, str(ruta)], check=True)
    return ruta


def _medidas_de(ruta: Path) -> set:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=width,height",
                        "-of", "csv=p=0", str(ruta)], capture_output=True, text=True, check=True)
    return {tuple(int(x) for x in li.split(",")[:2]) for li in r.stdout.split()}


sin_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="requiere ffmpeg")


@sin_ffmpeg
def test_directo_con_varias_resoluciones_queda_en_un_solo_mp4(tmp_path):
    from datetime import datetime
    tomas = [_video(tmp_path / f"{i}.flv", m, 300 + i * 100) for i, m in enumerate(["160x320", "216x432", "160x320"])]
    armado = tmp_path / "armado"
    armado.mkdir()
    (t,) = nube._armar(tomas, armado, 30, datetime(2026, 12, 27, 17))
    assert _medidas_de(armado / t["archivo"]) == {(216, 432)}
    assert abs(nube._duracion(armado / t["archivo"]) - 12) < 0.5
    assert [p.name for p in armado.iterdir()] == ["trozo_001.mp4"]


def _cuadros(ruta: Path) -> list[str]:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(ruta), "-map", "0:v", "-f", "framemd5", "-"], capture_output=True, text=True, check=True)
    return [li.split(",")[-1].strip() for li in r.stdout.splitlines() if not li.startswith("#")]


@sin_ffmpeg
@pytest.mark.parametrize("falla", [False, True])
def test_misma_resolucion_con_otra_configuracion_se_une_sin_convertir(tmp_path, monkeypatch, falla):
    """CLIP-182: TikTok cambia la configuración sin cambiar la medida; convertirlo tardaba horas en la máquina."""
    from datetime import datetime
    tomas = [_video(tmp_path / f"{i}.flv", "160x320", 300 + i * 100, f) for i, f in enumerate(
        [("-profile:v", "main", "-refs", "1"), ("-preset", "medium", "-profile:v", "high", "-refs", "4", "-x264-params", "cabac=1:8x8dct=1"),
         ("-profile:v", "main", "-refs", "1")])]
    originales, convertidos, parejo = [_cuadros(t) for t in tomas], [], nube._a_mp4_parejo
    monkeypatch.setattr(nube, "_a_mp4_parejo", lambda *a: (convertidos.append(1), parejo(*a)))
    if falla:
        def no(flv, mp4):
            raise nube.NubeError("no se pudo")
        monkeypatch.setattr(nube, "_a_mp4_copiando", no)
    armado = tmp_path / "armado"
    armado.mkdir()
    (t,) = nube._armar(tomas, armado, 30, datetime(2027, 1, 1, 17))
    assert abs(nube._duracion(armado / t["archivo"]) - 12) < 0.5 and [p.name for p in armado.iterdir()] == ["trozo_001.mp4"]
    assert convertidos == ([1] if falla else [])
    if not falla:
        assert _cuadros(armado / t["archivo"]) == sum(originales, [])


def test_cada_cuadro_clave_lleva_la_configuracion_que_le_toca(tmp_path):
    """Sin esto, el ffmpeg 6.1 de la máquina perdía los cuadros que siguen al cambio."""
    def conf(sps):
        return b"\x17\x00\0\0\0" + b"\x01\x64\x00\x1f\xff" + b"\xe1\x00\x02" + sps + b"\x01\x00\x01\x68"
    clave, otro, separador = b"\x17\x01\0\0\0\0\0\0\x01\x65", b"\x27\x01\0\0\0\0\0\0\x01\x41", b"\0\0\0\x01\x09"
    origen, destino = tmp_path / "a.flv", tmp_path / "b.flv"
    etiquetas = [(0, conf(b"g1")), (0, clave), (40, otro), (80, conf(b"g2")), (80, clave[:5] + separador + clave[5:])]
    origen.write_bytes(unir_flv.CABECERA + b"".join(unir_flv._etiqueta(unir_flv.VIDEO, ms, d_) for ms, d_ in etiquetas))
    unir_flv.configuracion_adentro(origen, destino)
    pps = b"\0\0\0\x01\x68"
    assert [(ms, d_) for _, ms, d_ in unir_flv.leer_etiquetas(destino)] == [
        (0, conf(b"g1")), (0, clave[:5] + b"\0\0\0\x02g1" + pps + clave[5:]), (40, otro),
        (80, clave[:5] + separador + b"\0\0\0\x02g2" + pps + clave[5:])]
    origen.write_bytes(unir_flv.CABECERA + unir_flv._etiqueta(unir_flv.VIDEO, 0, conf(b"g1")[:14]))
    with pytest.raises(ValueError, match="incompleta"):
        unir_flv.configuracion_adentro(origen, destino)


def test_solo_se_copia_h264_de_una_sola_medida():
    h264, otra, hevc = b"\x17\x00a", b"\x17\x00b", b"\x1c\x00c"
    medidas = {h264: (640, 1280), otra: (640, 1280), hevc: (640, 1280)}
    tramos = [{"config": h264}, {"config": otra}]
    assert nube._se_puede_copiar(tramos, medidas)
    assert not nube._se_puede_copiar(tramos, {**medidas, otra: (360, 720)})
    assert not nube._se_puede_copiar([*tramos, {"config": hevc}], medidas)


@sin_ffmpeg
def test_rearma_una_captura_en_pedacitos_y_los_guarda(tmp_path, monkeypatch):
    stream, papelera = tmp_path / "stream_data", tmp_path / "papelera"
    monkeypatch.setattr(nube, "STREAM_DATA", stream)
    final = stream / CAPTURA
    final.mkdir(parents=True)
    trozos = []
    for i, m in enumerate(["160x320", "216x432", "160x320"], 1):
        _video(final / f"trozo_{i:03d}.mp4", m, 300 + i * 100)
        trozos.append({"id": f"trozo_{i:03d}", "archivo": f"trozo_{i:03d}.mp4", "estado": "listo"})
    estado = {**YOLU, "origen": "nube", "estado": "terminado", "inicio": "2026-12-27T17:18:38", "trozo_min": 30,
              "trozos": trozos}
    directos.escribir_json(final / directos.ARCHIVO_ESTADO, estado)
    (final / nube.FLAG_PROCESAR).write_text("x")
    with pytest.raises(ValueError, match="procesar"):
        nube.rearmar(CAPTURA, papelera)
    (final / nube.FLAG_PROCESAR).unlink()
    assert nube.rearmar(CAPTURA, papelera) == {"antes": 3, "ahora": 1}
    nuevo = directos.leer_json(final / directos.ARCHIVO_ESTADO)
    assert len(nuevo["trozos"]) == 1 and nuevo["inicio"] == estado["inicio"] and nuevo["origen"] == "nube"
    assert _medidas_de(final / "trozo_001.mp4") == {(216, 432)}
    assert len(list((papelera / CAPTURA).glob("*.mp4"))) == 3 and not list((stream / "_nube").iterdir())
    with pytest.raises(ValueError, match="ya se rearmó"):
        nube.rearmar(CAPTURA, papelera)


# ── PC: quién graba, configuración y procesar ────────────────

@pytest.fixture
def opciones(monkeypatch):
    valores = {"DIRECTOS_AVISO_NUBE": "1"}
    monkeypatch.setattr(nube, "_opcion", lambda clave, defecto="": valores.get(clave) or defecto)
    return valores


def test_graba_la_pc_segun_el_modo_y_lo_que_ya_graba_la_nube(opciones, monkeypatch):
    activas = []
    monkeypatch.setattr(nube, "_llamar", lambda accion, **d_: {"ok": True, "activas": activas})
    assert nube.graba_la_pc(*CUENTA) is True
    activas.append("tiktok:elmatiwasi1")
    assert nube.graba_la_pc(*CUENTA) is False     # la nube empezó antes: termina ella
    opciones["DIRECTOS_GRABAR_EN"] = "pc"
    assert nube.graba_la_pc(*CUENTA) is True
    opciones["DIRECTOS_GRABAR_EN"] = "nube"
    activas.clear()
    assert nube.graba_la_pc(*CUENTA) is False
    opciones["DIRECTOS_AVISO_NUBE"] = "0"         # sin AWS configurado, la PC graba siempre
    assert nube.graba_la_pc(*CUENTA) is True


def test_sin_red_graba_la_pc(opciones, monkeypatch):
    def sin_red(accion, **datos):
        raise ConnectionError
    monkeypatch.setattr(nube, "_llamar", sin_red)
    assert nube.graba_la_pc(*CUENTA) is True


def test_el_vigilante_no_lanza_el_grabador_si_graba_la_nube(tmp_path, monkeypatch):
    import types
    monkeypatch.setattr(vigilante, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(vigilante.tipos_directo, "obtener", lambda p: types.SimpleNamespace(en_vivo=lambda u: True))
    lanzados = []
    monkeypatch.setattr(vigilante, "lanzar_grabador", lambda nicho, cuenta: lanzados.append(cuenta) or 1)
    monkeypatch.setattr(vigilante.nube, "graba_la_pc", lambda p, u: False)
    assert "la graba la nube" in vigilante.revisar_cuenta("tio_yolu", YOLU) and lanzados == []
    monkeypatch.setattr(vigilante.nube, "graba_la_pc", lambda p, u: True)
    vigilante.revisar_cuenta("tio_yolu", YOLU)
    assert len(lanzados) == 1


def test_configuracion_valida_y_llega_a_aws(opciones, monkeypatch):
    from app.publicacion import remoto_aws
    from app.services import env_manager
    monkeypatch.setattr(env_manager, "escribir_clave_interna", opciones.__setitem__)
    assert nube.configuracion() == {"modo": "auto", "dia_h": 2, "mes_h": 20, "total_h": 150, "total_gb": 80}
    r = nube.guardar_configuracion({"modo": "nube", "dia_h": 0, "mes_h": 12.5})
    assert (r["modo"], r["dia_h"], r["mes_h"]) == ("nube", 0, 12.5)
    for malo in ({"modo": "otro"}, {"dia_h": -1}, {"dia_h": 25}):
        with pytest.raises(ValueError):
            nube.guardar_configuracion(malo)
    enviados = []

    class Cliente:
        def invoke(self, FunctionName, InvocationType, Payload):
            enviados.append(json.loads(Payload))
            return {"Payload": io.BytesIO(b'{"ok": true, "objetivos": 1}')}
    remoto_aws.sincronizar_directos([YOLU], Cliente(), config=r)
    assert enviados[0]["config"]["modo"] == "nube"


def test_lo_de_la_nube_solo_se_procesa_si_se_pide(tmp_path, monkeypatch):
    from app.services import pipeline_runner
    monkeypatch.setattr(vigilante, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(nube, "STREAM_DATA", tmp_path)
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: [])
    monkeypatch.setattr(vigilante, "_procesar_activado", lambda *a: True)
    lanzados = []
    monkeypatch.setattr(pipeline_runner, "launch_trozo", lambda ruta, sesion, nicho: lanzados.append(sesion) or "run")
    trozo = {"id": "trozo_001", "archivo": "trozo_001.mp4", "bytes": 10_000_000, "estado": "listo"}
    directos.escribir_json(tmp_path / CAPTURA / directos.ARCHIVO_ESTADO,
                           {**YOLU, "estado": "terminado", "origen": "nube", "trozos": [trozo]})
    vigilante.procesar_trozos()
    assert lanzados == []
    nube.pedir_proceso(CAPTURA)
    vigilante.procesar_trozos()
    vigilante.procesar_trozos()
    assert lanzados == [f"{CAPTURA}_c001"]
    with pytest.raises(ValueError):
        nube.pedir_proceso("directo_que_no_existe")


# ── CLIP-176: la máquina de AWS trae lo mismo que la PC, solo leyendo ───

@pytest.fixture
def maquina(pc, monkeypatch, tmp_path):
    """(pasar a la máquina, pasar a la PC): dos discos distintos frente al mismo cubo."""
    stream, _ = pc
    otra = tmp_path / "maquina"
    otra.mkdir()
    como_pc = nube._llamar
    monkeypatch.setenv("CLIPEO_NICHOS_MAQUINA", "tio_yolu")
    monkeypatch.setenv("CLIPEO_CUBO_VIDEOS", "clipeo-videos-test")
    monkeypatch.setenv("DIRECTOS_MOTOR", "0")
    monkeypatch.setattr(nube.nube_maquina, "_s3", None)
    monkeypatch.setattr(nube.nube_maquina, "STREAM_DATA", otra)

    def pasar(a_maquina):
        monkeypatch.setenv("DIRECTOS_TRAER", "tio_yolu" if a_maquina else "")
        for m in (nube, vigilante):
            monkeypatch.setattr(m, "STREAM_DATA", otra if a_maquina else stream)
        monkeypatch.setattr(nube, "_llamar", nube.nube_maquina.llamar if a_maquina else como_pc)
    return pasar, stream, otra


@pytest.mark.parametrize("primero_la_pc", [True, False])
def test_el_mismo_directo_llega_entero_a_la_pc_y_a_la_maquina(maquina, tmp_path, primero_la_pc):
    pasar, stream, otra = maquina
    subir_directo(tmp_path)
    for a_maquina in ((False, True) if primero_la_pc else (True, False)):
        pasar(a_maquina)
        for vuelta in range(2):      # la segunda vuelta no lo repite
            nube.consultar()
            assert nube.traer_pendientes() == (1 if vuelta == 0 else 0)
    videos = [(c / CAPTURA / "trozo_001.mp4").read_bytes() for c in (stream, otra)]
    assert videos[0] == videos[1] and len(d.archivos(CAPTURA)) == 4
    shutil.rmtree(otra / CAPTURA)    # borrado en la máquina: no vuelve solo
    pasar(True)
    nube.consultar()
    assert nube.traer_pendientes() == 0


def test_lo_que_ya_tiene_la_pc_se_borra_a_los_7_dias(maquina, tmp_path, monkeypatch):
    pasar, _, _ = maquina
    subir_directo(tmp_path)
    pasar(False)
    nube.consultar()
    nube.traer_pendientes()
    ahora = almacen.ahora()
    monkeypatch.setattr(almacen, "ahora", lambda: ahora + timedelta(days=6, hours=23))
    assert d.capturas() == [] and len(d.archivos(CAPTURA)) == 4
    monkeypatch.setattr(almacen, "ahora", lambda: ahora + timedelta(days=7, hours=1))
    assert d.capturas() == [] and d.archivos(CAPTURA) == [] and d.leer_estado(CAPTURA) is None


def test_lo_de_otros_clientes_se_borra_como_siempre(maquina, tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPEO_NICHOS_MAQUINA", "otro")
    subir_directo(tmp_path)
    assert api.handler({"accion": "directo_borrar", "captura": CAPTURA})["borrados"] == 5
    assert d.leer_estado(CAPTURA) is None


def test_la_maquina_espera_a_que_termine_y_solo_ve_sus_clientes(maquina, tmp_path, monkeypatch):
    pasar, _, _ = maquina
    subir_directo(tmp_path, estado="grabando")
    otro = CAPTURA.replace("elmatiwasi1", "x")
    d.guardar_estado(otro, {**YOLU, "nicho": "tio", "estado": "terminado"})
    pasar(True)
    (c,) = nube.nube_maquina.llamar("directos_nube")["capturas"]
    assert (c["captura"], c["estado"]) == (CAPTURA, "grabando")
    monkeypatch.setattr(nube.nube_maquina, "CORTADA", timedelta(seconds=-1))
    assert nube.nube_maquina.llamar("directos_nube")["capturas"][0]["estado"] == "interrumpido"


def test_la_maquina_no_vigila_ni_dice_que_la_pc_esta_prendida(maquina, monkeypatch):
    pasar, _, _ = maquina
    pasar(True)
    monkeypatch.setenv("PUBLICACION_REMOTO", "aws")
    monkeypatch.setenv("DIRECTOS_AVISO_NUBE", "1")
    monkeypatch.setattr(nube, "_bucle_descarga", lambda: None)
    monkeypatch.setattr(vigilante, "_hilo", None)
    assert not nube.disponible() and vigilante.sincronizar_nube() is None
    vigilante.iniciar()
    assert [h.name for h in nube._hilos] == ["nube-descarga"] and vigilante._hilo is None
    with pytest.raises(ValueError):
        nube.nube_maquina.llamar("directos", objetivos=[])
    nube._detener.clear()


def test_los_clientes_de_la_maquina_son_los_mismos_en_todas_partes():
    import re
    def buscar(ruta, patron):
        return re.search(patron, (RAIZ / ruta).read_text(encoding="utf-8")).group(1)
    maq = re.findall(r'"(\w+)"', buscar("infra/aws/maquina.py", r"NICHOS = [^\n]*?, \(([^)]*)\)"))
    assert maq == buscar("infra/servidor/instalar.sh", r"TRAER=(\w[\w,]*)").split(",")
    assert maq == buscar("infra/aws/template.yaml", r"NichosMaquina:\n    Type: String\n    Default: (\S+)").split(",")
