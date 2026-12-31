"""CLIP-109: publicación delegada en AWS — Lambdas (infra/aws/funciones) y EjecutorAws de la PC.

AWS simulado con moto; Facebook simulado con requests-mock. Sin red ni cuenta real.
"""

import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "legacy" / "backend"))
sys.path.insert(0, str(RAIZ / "infra" / "aws" / "funciones"))
os.environ["PUBLICACION_MOTOR"] = "0"

from moto import mock_aws  # noqa: E402

from app.publicacion import cola, cuentas, db, delegada, horarios, remoto, remoto_aws  # noqa: E402
from app.publicacion import facebook, tiktok, youtube  # noqa: E402
from clipeo_nube import almacen, api, publicador  # noqa: E402

REGION = "us-east-2"
PUBLICADOR_ARN = "arn:aws:lambda:us-east-2:123456789012:function:clipeo-publicador"
API = facebook.API
TOKEN = "TOKEN-SECRETO-DE-PAGINA"
LIMA = horarios.ZONA


@pytest.fixture
def aws(monkeypatch):
    for m in (tiktok, youtube, facebook):      # el publicador cambia `credenciales`: que no pase a la prueba siguiente
        monkeypatch.setattr(m, "credenciales", m.credenciales)
    for k, v in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_SESSION_TOKEN": "test",
                 "AWS_DEFAULT_REGION": REGION, "AWS_REGION": REGION, "CLIPEO_TABLA": "clipeo-encargos",
                 "CLIPEO_BUCKET": "clipeo-videos-test", "CLIPEO_GRUPO": "clipeo",
                 "CLIPEO_PUBLICADOR_ARN": PUBLICADOR_ARN,
                 "CLIPEO_SCHEDULER_ROL_ARN": "arn:aws:iam::123456789012:role/clipeo-scheduler-rol"}.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        almacen.reiniciar_clientes()
        boto3.client("dynamodb", region_name=REGION).create_table(
            TableName="clipeo-encargos", BillingMode="PROVISIONED",
            ProvisionedThroughput={"ReadCapacityUnits": 2, "WriteCapacityUnits": 2},
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}])
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket="clipeo-videos-test", CreateBucketConfiguration={"LocationConstraint": REGION})
        boto3.client("scheduler", region_name=REGION).create_schedule_group(Name="clipeo")
        dlq = boto3.client("sqs", region_name=REGION).create_queue(QueueName="clipeo-dlq")
        arn = boto3.client("sqs", region_name=REGION).get_queue_attributes(
            QueueUrl=dlq["QueueUrl"], AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        monkeypatch.setenv("CLIPEO_DLQ_ARN", arn)
        monkeypatch.setenv("CLIPEO_DLQ_URL", dlq["QueueUrl"])
        recuperaciones = []
        monkeypatch.setattr(almacen, "pedir_recuperacion", recuperaciones.append)
        yield recuperaciones
        almacen.reiniciar_clientes()


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch):
    monkeypatch.setattr(facebook, "_dormir", lambda s: None)
    monkeypatch.setattr(tiktok, "_dormir", lambda s: None)
    monkeypatch.setattr(youtube, "_dormir", lambda s: None)
    monkeypatch.setattr(facebook, "duracion_s", lambda ruta: None)


def subir_video(eid: str, contenido: bytes = b"\x00" * 2048) -> None:
    boto3.client("s3", region_name=REGION).put_object(Bucket="clipeo-videos-test",
                                                      Key=almacen.clave_video(eid), Body=contenido)


def guardar_token(nicho="tio_yolu"):
    api.handler({"accion": "cuenta", "plataforma": "facebook", "nicho": nicho,
                 "datos": {"open_id": "PAGINA1", "access_token": TOKEN}})


def encargo(eid="pub1-abc", version=1, hora=None, **extra) -> dict:
    hora = hora or (datetime.now(LIMA) + timedelta(hours=2)).replace(microsecond=0)
    return {"id": eid, "version": version, "plataforma": "facebook", "nicho": "tio_yolu",
            "hora": hora.isoformat(), "slot": "2026-12-07T12", "titulo": "Título",
            "texto": "Descripción #tag", "metadatos": json.dumps({"descripcion": "Descripción #tag"}),
            "duracion_s": 30.0, **extra}


def _reels(m) -> list[str]:
    return [str(r.body) for r in m.request_history if r.method == "POST" and r.url.endswith("/video_reels")]


def schedule(eid):
    return boto3.client("scheduler", region_name=REGION).get_schedule(Name=eid, GroupName="clipeo")


def facebook_ok(m, video_id="V123"):
    m.post(f"{API}/PAGINA1/video_reels", [{"json": {"video_id": video_id, "upload_url": "https://rupload.test/x"}},
                                          {"json": {"success": True}}])
    m.post("https://rupload.test/x", json={"success": True})
    m.get(f"{API}/{video_id}", json={"status": {"video_status": "ready",
                                                "uploading_phase": {"status": "complete"},
                                                "processing_phase": {"status": "complete"},
                                                "publishing_phase": {"status": "complete"}}})


# ── clipeo-api ───────────────────────────────────────────────

def test_encargar_crea_programado_y_programa_a_la_hora_en_utc(aws):
    subir_video("pub1-abc")
    hora = datetime(2030, 1, 5, 12, 0, tzinfo=LIMA)
    assert api.handler({"accion": "encargar", "encargo": encargo(hora=hora)}) == {"ok": True}
    it = almacen.leer("pub1-abc")
    assert (it["estado"], it["version"], it["hora"]) == ("programado", 1, "2030-01-05T17:00:00+00:00")
    s = schedule("pub1-abc")
    assert s["ScheduleExpression"] == "at(2030-01-05T17:00:00)"
    assert s["Target"]["Arn"] == PUBLICADOR_ARN
    assert json.loads(s["Target"]["Input"]) == {"id": "pub1-abc", "version": 1}
    assert s["Target"]["RetryPolicy"]["MaximumRetryAttempts"] == 0


def test_encargar_sin_video_lo_pide(aws):
    r = api.handler({"accion": "encargar", "encargo": encargo()})
    assert r["error"] == "video_faltante"
    assert almacen.leer("pub1-abc") is None


def test_hora_pasada_sale_en_un_minuto(aws):
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo(hora=datetime(2020, 1, 1, 9, tzinfo=LIMA))})
    hora = datetime.fromisoformat(almacen.leer("pub1-abc")["hora"])
    assert timedelta(0) < hora - datetime.now(timezone.utc) <= timedelta(minutes=1, seconds=5)


def test_reprogramar_y_reintento_idempotente(aws):
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    nueva = datetime(2030, 2, 1, 8, 0, tzinfo=LIMA)
    assert api.handler({"accion": "encargar", "encargo": encargo(version=2, hora=nueva)}) == {"ok": True}
    assert api.handler({"accion": "encargar", "encargo": encargo(version=2, hora=nueva)}) == {"ok": True}
    it = almacen.leer("pub1-abc")
    assert (it["version"], it["hora"]) == (2, "2030-02-01T13:00:00+00:00")
    assert json.loads(schedule("pub1-abc")["Target"]["Input"])["version"] == 2


def test_plataforma_no_soportada(aws):
    r = api.handler({"accion": "encargar", "encargo": encargo(plataforma="kick")})
    assert r["error"] == "plataforma"


def test_cancelar_programado_borra_programacion_y_video(aws):
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    assert api.handler({"accion": "cancelar", "id": "pub1-abc"})["cancelado"] is True
    assert almacen.leer("pub1-abc")["estado"] == "cancelado"
    assert not almacen.video_existe("pub1-abc")
    with pytest.raises(Exception):
        schedule("pub1-abc")
    assert api.handler({"accion": "cancelar", "id": "no-existe"})["cancelado"] is True


def test_token_en_ssm_cifrado_y_se_borra(aws):
    guardar_token()
    p = boto3.client("ssm", region_name=REGION).get_parameter(
        Name="/clipeo/cuentas/facebook/tio_yolu", WithDecryption=False)["Parameter"]
    assert p["Type"] == "SecureString"
    assert almacen.leer_cuenta("facebook", "tio_yolu")["access_token"] == TOKEN
    api.handler({"accion": "cuenta", "plataforma": "facebook", "nicho": "tio_yolu", "datos": None})
    assert almacen.leer_cuenta("facebook", "tio_yolu") is None


# ── clipeo-publicador ────────────────────────────────────────

def test_publica_con_el_publicador_de_la_pc(aws, requests_mock):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    facebook_ok(requests_mock)
    assert publicador.handler({"id": "pub1-abc", "version": 1}) == {"publicado": True}
    it = almacen.leer("pub1-abc")
    assert (it["estado"], it["resultado"], it["publish_id"]) == ("terminado", "en_bandeja", "V123")
    assert not almacen.video_existe("pub1-abc")
    assert TOKEN not in json.dumps(it)   # el token nunca queda en el encargo ni en sus eventos
    finish = [b for b in _reels(requests_mock) if "upload_phase=finish" in b]
    assert len(finish) == 1 and "Descripci" in finish[0]


def test_version_vieja_o_doble_disparo_no_publica(aws, requests_mock):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    api.handler({"accion": "encargar", "encargo": encargo(version=2)})
    facebook_ok(requests_mock)
    assert publicador.handler({"id": "pub1-abc", "version": 1})["publicado"] is False
    assert not requests_mock.called
    assert publicador.handler({"id": "pub1-abc", "version": 2})["publicado"] is True
    assert publicador.handler({"id": "pub1-abc", "version": 2})["publicado"] is False   # segundo disparo
    assert len([b for b in _reels(requests_mock) if "upload_phase=start" in b]) == 1


def test_lo_que_ya_salio_no_se_cancela_ni_reprograma(aws, requests_mock):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    facebook_ok(requests_mock)
    publicador.handler({"id": "pub1-abc", "version": 1})
    assert api.handler({"accion": "cancelar", "id": "pub1-abc"})["cancelado"] is False
    assert api.handler({"accion": "encargar", "encargo": encargo(version=2)})["error"] == "no_modificable"


def test_token_invalido_devuelve_y_pide_reconexion(aws, requests_mock):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    requests_mock.post(f"{API}/PAGINA1/video_reels", status_code=400,
                       json={"error": {"code": 190, "message": "token"}})
    publicador.handler({"id": "pub1-abc", "version": 1})
    it = almacen.leer("pub1-abc")
    assert (it["resultado"], it["cuenta"], it["codigo"]) == ("devolver", "reconectar", "fb_190")


def test_duracion_fuera_de_rango_no_llama_a_facebook(aws, requests_mock):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo(duracion_s=120.0)})
    publicador.handler({"id": "pub1-abc", "version": 1})
    assert almacen.leer("pub1-abc")["resultado"] == "error"
    assert not requests_mock.called


def test_sin_token_en_el_remoto_pide_reconexion(aws, requests_mock):
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    publicador.handler({"id": "pub1-abc", "version": 1})
    it = almacen.leer("pub1-abc")
    assert (it["resultado"], it["cuenta"]) == ("devolver", "reconectar")


def test_enviando_colgado_se_recupera_preguntando_a_facebook(aws, requests_mock):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    viejo = almacen.iso(datetime.now(timezone.utc) - timedelta(minutes=20))
    almacen.actualizar("pub1-abc", {"estado": "enviando", "enviando_desde": viejo, "publish_id": "V9"})
    estados = api.handler({"accion": "consultar", "ids": ["pub1-abc"]})["estados"]
    assert estados[0]["estado"] == "enviando"
    assert aws == ["pub1-abc"]
    api.handler({"accion": "consultar", "ids": ["pub1-abc"]})
    assert aws == ["pub1-abc"]   # se pide una sola vez
    requests_mock.get(f"{API}/V9", json={"status": {"publishing_phase": {"status": "complete"}}})
    assert publicador.handler({"id": "pub1-abc", "modo": "recuperar"})["resultado"] == "en_bandeja"
    assert len([r for r in requests_mock.request_history if r.method == "POST"]) == 0   # nunca reenvía


# ── PC: EjecutorAws + sincronizador ──────────────────────────

class LambdaLocal:
    """Cliente de Lambda que llama a clipeo-api en el mismo proceso (sobre moto)."""

    def __init__(self):
        self.acciones = []

    def invoke(self, FunctionName, InvocationType, Payload):
        evento = json.loads(Payload)
        self.acciones.append(evento["accion"])
        return {"StatusCode": 200, "Payload": io.BytesIO(json.dumps(api.handler(evento)).encode())}


@pytest.fixture
def pc(aws, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pub.db")
    monkeypatch.setenv("PUBLICACION_REMOTO", "aws")
    cliente = LambdaLocal()
    ej = remoto_aws.EjecutorAws(cliente=cliente)
    monkeypatch.setattr(remoto, "_aws", ej)
    monkeypatch.setattr(remoto_aws, "_duracion", lambda ruta: 30.0)

    class Resp:
        status_code = 200

    def put(url, data, headers, timeout):   # la URL firmada: se sube directo al S3 simulado
        eid = url.split("videos/")[1].split(".mp4")[0]
        subir_video(eid, data.read())
        return Resp()

    monkeypatch.setattr(remoto_aws.requests, "put", put)
    conn = db.conectar()
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\x00" * 4096)
    yield conn, ej, cliente, video
    conn.close()


def _cuenta_facebook(conn):
    return cuentas.conectar(conn, "tio_yolu", "real", nombre="NandoClips-yol", plataforma="facebook",
                            tokens={"open_id": "PAGINA1", "access_token": TOKEN})


def test_pasar_a_remoto_copia_el_token_y_encarga_con_su_hora(pc, requests_mock):
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    pub = cola.encolar(conn, "20261206_1", "c1", "tio_yolu", str(video), "Título", plataforma="facebook")
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    assert almacen.leer_cuenta("facebook", "tio_yolu")["access_token"] == TOKEN

    momento = datetime.now(LIMA)
    delegada.sincronizar(conn, cuentas.listar(conn), momento, lambda c, m: None)
    p = cola.obtener(conn, pub["id"])
    assert p["estado"] == "encargada" and p["remoto_pendiente"] == 1
    assert almacen.leer(p["remoto_id"])["estado"] == "programado"
    assert almacen.video_existe(p["remoto_id"])

    # Llega la hora (el Scheduler dispara el publicador) y la PC trae el resultado en la próxima revisión
    facebook_ok(requests_mock)
    publicador.handler({"id": p["remoto_id"], "version": p["remoto_version"]})
    delegada.sincronizar(conn, cuentas.listar(conn), momento, lambda c, m: None)
    p = cola.obtener(conn, pub["id"])
    assert p["estado"] == "en_bandeja" and p["publish_id"] == "V123" and p["remoto_pendiente"] == 0


def test_volver_a_local_cancela_y_borra_el_token(pc):
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    pub = cola.encolar(conn, "20261206_1", "c1", "tio_yolu", str(video), "Título", plataforma="facebook")
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    remoto_id = cola.obtener(conn, pub["id"])["remoto_id"]
    delegada.cambiar_ejecucion(conn, c["id"], "local")
    assert cola.obtener(conn, pub["id"])["estado"] == "en_cola"
    assert almacen.leer(remoto_id)["estado"] == "cancelado"
    assert almacen.leer_cuenta("facebook", "tio_yolu") is None


def test_el_token_se_sube_una_vez_y_otra_vez_si_se_reconecta(pc):
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    for _ in range(3):
        delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert cliente.acciones.count("cuenta") == 1
    cuentas.conectar(conn, "tio_yolu", "real", plataforma="facebook",
                     tokens={"open_id": "PAGINA1", "access_token": "TOKEN-NUEVO"})
    # (la reconexión real ocurre más tarde: su sello es más nuevo que el de la primera conexión)
    conn.execute("UPDATE cuentas SET conectada_en = ? WHERE id = ?", ("2099-01-01T00:00:00-05:00", c["id"]))
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert cliente.acciones.count("cuenta") == 2
    assert almacen.leer_cuenta("facebook", "tio_yolu")["access_token"] == "TOKEN-NUEVO"


def test_tiktok_sin_secretos_de_app_no_pasa_a_remoto(pc, monkeypatch):
    conn, *_ = pc

    def sin_secretos():
        raise ValueError("Faltan credenciales de TikTok en Configuración: TIKTOK_CLIENT_SECRET")

    monkeypatch.setattr(tiktok, "credenciales", sin_secretos)
    c = cuentas.conectar(conn, "tio_yolu", "real", plataforma="tiktok", tokens={"access_token": "x"})
    with pytest.raises(delegada.CambioNoPosible, match="TIKTOK_CLIENT_SECRET"):
        delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    assert cuentas.obtener(conn, c["id"])["ejecucion"] == "local"


def test_sin_credencial_de_aws_es_remoto_no_disponible(monkeypatch):
    class Roto:
        def invoke(self, **kw):
            raise RuntimeError("sin red")
    with pytest.raises(remoto.RemotoNoDisponible):
        remoto_aws.EjecutorAws(cliente=Roto()).consultar(["x"])


def test_encargos_nuevos_con_presupuesto_por_revision(pc, monkeypatch):
    """La subida de videos no frena al motor: pasado el presupuesto, lo nuevo espera a la próxima
    revisión (lo más próximo a salir primero), y cada cuenta encarga al menos uno por revisión."""
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    otra = cuentas.conectar(conn, "zapatillas_peru", "real", plataforma="facebook",
                            tokens={"open_id": "PAGINA2", "access_token": TOKEN})
    pubs = [cola.encolar(conn, "20261206_1", f"c{i}", "tio_yolu", str(video), "T", plataforma="facebook")
            for i in range(3)]
    pz = cola.encolar(conn, "20261206_1", "z1", "zapatillas_peru", str(video), "T", plataforma="facebook")
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    delegada.cambiar_ejecucion(conn, otra["id"], "remoto")
    monkeypatch.setattr(delegada, "_presupuesto", lambda: 0.0)
    notas = []
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: notas.append(m))
    estados = [cola.obtener(conn, p["id"])["estado"] for p in pubs]
    assert estados == ["encargada", "en_cola", "en_cola"]   # el primero de la fila (el más próximo)
    assert cola.obtener(conn, pz["id"])["estado"] == "encargada"   # la otra cuenta no espera
    assert any("2 por encargar" in n for n in notas)
    for _ in range(2):
        delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert all(cola.obtener(conn, p["id"])["estado"] == "encargada" for p in pubs)


@pytest.mark.parametrize("valor, esperado", [("", 120.0), ("300", 300.0), ("0", None), ("x", 120.0)])
def test_presupuesto_configurable(monkeypatch, valor, esperado):
    """CLIP-113: PUBLICACION_PRESUPUESTO_ENCARGOS_S; 0 = sin límite; vacío o inválido = el de siempre."""
    from app.publicacion import simulado
    monkeypatch.setattr(simulado, "_opcion", lambda clave, default="": valor)
    assert delegada._presupuesto() == esperado


def test_sin_limite_encarga_toda_la_cola(pc, monkeypatch):
    """CLIP-113: con presupuesto 0 (sin límite) una sola revisión encarga todo, aunque el reloj avance."""
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    pubs = [cola.encolar(conn, "20261206_1", f"c{i}", "tio_yolu", str(video), "T", plataforma="facebook")
            for i in range(3)]
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    monkeypatch.setattr(delegada, "_presupuesto", lambda: None)
    reloj = iter(range(0, 10_000, 500))
    monkeypatch.setattr(delegada, "_reloj", lambda: next(reloj))
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert all(cola.obtener(conn, p["id"])["estado"] == "encargada" for p in pubs)


# ── CLIP-112: alertas ────────────────────────────────────────

@pytest.fixture
def avisos(monkeypatch):
    enviados = []
    monkeypatch.setattr(almacen, "avisar", lambda asunto, texto: enviados.append((asunto, texto)) or True)
    return enviados


def test_si_no_sale_bien_avisa_por_correo_sin_el_token(aws, requests_mock, avisos):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    requests_mock.post(f"{API}/PAGINA1/video_reels", status_code=400,
                       json={"error": {"code": 190, "message": "token"}})
    publicador.handler({"id": "pub1-abc", "version": 1})
    assert len(avisos) == 1
    asunto, texto = avisos[0]
    assert "facebook · tio_yolu" in asunto and "volvió a la cola" in asunto
    assert "reconectarse" in texto and "(Lima)" in texto and TOKEN not in asunto + texto


def test_si_sale_bien_no_avisa(aws, requests_mock, avisos):
    guardar_token()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo()})
    facebook_ok(requests_mock)
    publicador.handler({"id": "pub1-abc", "version": 1})
    assert avisos == []


def test_aviso_real_por_sns_y_nunca_rompe(aws, monkeypatch):
    sns = boto3.client("sns", region_name=REGION)
    tema = sns.create_topic(Name="clipeo-alertas")["TopicArn"]
    assert almacen.avisar("x", "y") is False   # sin tema configurado no hace nada
    monkeypatch.setenv("CLIPEO_ALERTAS_ARN", tema)
    assert almacen.avisar("Clipeo: prueba", "texto") is True
    monkeypatch.setenv("CLIPEO_ALERTAS_ARN", tema + "-no-existe")
    assert almacen.avisar("Clipeo: prueba", "texto") is False


def test_salud_cuenta_los_disparos_fallidos_y_el_panel_alerta(pc):
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert delegada.salud_remota == {"dlq": 0}
    boto3.client("sqs", region_name=REGION).send_message(QueueUrl=os.environ["CLIPEO_DLQ_URL"], MessageBody="{}")
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert delegada.salud_remota == {"dlq": 1}

    from app.routers import publicaciones
    alertas = publicaciones._alertas("facebook", cuentas.obtener(conn, c["id"]), {}, None)
    assert any("no pudo disparar 1" in a["texto"] for a in alertas)
    local = cuentas.conectar(conn, "franco_vidal", "real", plataforma="facebook", tokens={"access_token": "x"})
    assert not publicaciones._alertas("facebook", local, {}, None)   # solo en las cuentas remotas


# ── CLIP-110: TikTok y YouTube desde AWS ─────────────────────

TT = tiktok.API
VENCIDO = (datetime.now(LIMA) - timedelta(hours=1)).isoformat()


def token_tiktok(conexion="2026-12-01T10:00:00-05:00", access_vence=None):
    api.handler({"accion": "app", "plataforma": "tiktok", "datos": {"client_key": "CK", "client_secret": "CS"}})
    return api.handler({"accion": "cuenta", "plataforma": "tiktok", "nicho": "tio_yolu", "datos": {
        "open_id": "OPEN1", "access_token": "AT-VIEJO", "refresh_token": "RT-1", "conexion": conexion,
        "access_vence": access_vence or (datetime.now(LIMA) + timedelta(hours=20)).isoformat()}})


def tiktok_ok(m, *estados):
    m.post(f"{TT}/v2/post/publish/inbox/video/init/", json={
        "data": {"publish_id": "v_inbox_1", "upload_url": "https://up.tiktok/u1"},
        "error": {"code": "ok", "message": "", "log_id": "L1"}})
    m.put("https://up.tiktok/u1", status_code=201)
    m.post(f"{TT}/v2/post/publish/status/fetch/", [
        {"json": {"data": {"status": e, "fail_reason": None}, "error": {"code": "ok", "log_id": "L2"}}}
        for e in (estados or ("SEND_TO_USER_INBOX",))])


def test_el_sello_de_conexion_protege_el_token_renovado(aws):
    assert token_tiktok()["aceptado"] is True
    # La PC reinicia y vuelve a mandar su copia (mismo sello): no pisa lo que AWS tenga.
    almacen.guardar_cuenta("tiktok", "tio_yolu", {**almacen.leer_cuenta("tiktok", "tio_yolu"),
                                                  "access_token": "AT-RENOVADO-EN-AWS"})
    assert token_tiktok()["aceptado"] is False
    assert almacen.leer_cuenta("tiktok", "tio_yolu")["access_token"] == "AT-RENOVADO-EN-AWS"
    # Reconexión en la PC (sello más nuevo): sí entra.
    assert token_tiktok(conexion="2026-12-07T09:00:00-05:00")["aceptado"] is True
    assert almacen.leer_cuenta("tiktok", "tio_yolu")["access_token"] == "AT-VIEJO"


def test_devolver_cuenta_trae_el_token_y_lo_borra(aws):
    token_tiktok()
    r = api.handler({"accion": "devolver_cuenta", "plataforma": "tiktok", "nicho": "tio_yolu"})
    assert r["datos"]["refresh_token"] == "RT-1" and "conexion" not in r["datos"]
    assert almacen.leer_cuenta("tiktok", "tio_yolu") is None
    assert api.handler({"accion": "devolver_cuenta", "plataforma": "tiktok", "nicho": "tio_yolu"})["datos"] is None


def test_tiktok_renueva_en_aws_y_publica_en_la_bandeja(aws, requests_mock):
    token_tiktok(access_vence=VENCIDO)
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo(plataforma="tiktok")})
    requests_mock.post(f"{TT}/v2/oauth/token/", json={
        "access_token": "AT-NUEVO", "expires_in": 86400, "refresh_token": "RT-2",
        "refresh_expires_in": 31536000, "open_id": "OPEN1", "scope": "video.upload"})
    tiktok_ok(requests_mock)
    assert publicador.handler({"id": "pub1-abc", "version": 1}) == {"publicado": True}
    cuenta = almacen.leer_cuenta("tiktok", "tio_yolu")
    assert (cuenta["access_token"], cuenta["refresh_token"]) == ("AT-NUEVO", "RT-2")   # rotó y quedó en AWS
    assert cuenta["conexion"] == "2026-12-01T10:00:00-05:00"                          # mismo sello
    renov = [r for r in requests_mock.request_history if r.url.endswith("/oauth/token/")][0]
    assert "client_secret=CS" in renov.body and "refresh_token=RT-1" in renov.body
    init = [r for r in requests_mock.request_history if r.url.endswith("/inbox/video/init/")][0]
    assert init.headers["Authorization"] == "Bearer AT-NUEVO"
    it = almacen.leer("pub1-abc")
    assert (it["resultado"], it["publish_id"]) == ("en_bandeja", "v_inbox_1")
    assert "AT-NUEVO" not in json.dumps(it) and "CS" not in json.dumps(it.get("eventos"))


def test_sin_secretos_de_app_no_puede_renovar_y_pide_reconexion(aws, requests_mock, avisos):
    api.handler({"accion": "cuenta", "plataforma": "tiktok", "nicho": "tio_yolu", "datos": {
        "access_token": "AT", "refresh_token": "RT", "access_vence": VENCIDO, "conexion": "2026-12-01T10:00:00-05:00"}})
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo(plataforma="tiktok")})
    publicador.handler({"id": "pub1-abc", "version": 1})
    it = almacen.leer("pub1-abc")
    assert (it["resultado"], it["cuenta"], it["codigo"]) == ("devolver", "reconectar", "sin_credenciales")
    assert not requests_mock.called and len(avisos) == 1


class SinTiempo:
    def get_remaining_time_in_millis(self):
        return 30_000   # menos que el margen: cualquier espera corta


def test_envio_largo_se_confirma_en_una_verificacion_posterior(aws, requests_mock):
    token_tiktok()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo(plataforma="tiktok")})
    tiktok_ok(requests_mock, "PROCESSING_UPLOAD", "SEND_TO_USER_INBOX")
    r = publicador.handler({"id": "pub1-abc", "version": 1}, SinTiempo())
    assert r == {"publicado": False, "verificando": True}
    it = almacen.leer("pub1-abc")
    assert (it["estado"], it["verificaciones"], it["publish_id"]) == ("verificando", 1, "v_inbox_1")
    disparo = json.loads(schedule("pub1-abc-v1")["Target"]["Input"])
    assert disparo == {"id": "pub1-abc", "modo": "verificar"}
    # Mientras verifica, la PC no puede reprogramarlo ni cancelarlo
    assert api.handler({"accion": "encargar", "encargo": encargo(plataforma="tiktok", version=2)})["error"] == "no_modificable"
    assert api.handler({"accion": "cancelar", "id": "pub1-abc"})["cancelado"] is False

    assert publicador.handler({"id": "pub1-abc", "modo": "verificar"}) == {"verificado": True, "resultado": "en_bandeja"}
    assert len([r for r in requests_mock.request_history if r.url.endswith("/inbox/video/init/")]) == 1   # nunca reenvía
    assert almacen.leer("pub1-abc")["resultado"] == "en_bandeja"


def test_sin_confirmacion_tras_las_verificaciones_es_sin_confirmar(aws, requests_mock, avisos, monkeypatch):
    monkeypatch.setattr(publicador, "MAX_VERIFICACIONES", 2)
    token_tiktok()
    subir_video("pub1-abc")
    api.handler({"accion": "encargar", "encargo": encargo(plataforma="tiktok")})
    tiktok_ok(requests_mock, "PROCESSING_DOWNLOAD")
    publicador.handler({"id": "pub1-abc", "version": 1}, SinTiempo())
    assert publicador.handler({"id": "pub1-abc", "modo": "verificar"})["verificaciones"] == 1
    assert almacen.leer("pub1-abc")["verificaciones"] == 2
    assert publicador.handler({"id": "pub1-abc", "modo": "verificar"})["resultado"] == "sin_confirmar"
    assert len(avisos) == 1 and "no se sabe" in avisos[0][0]


def test_verificacion_que_no_llego_se_pide_desde_consultar(aws, monkeypatch):
    almacen.crear({"id": "pub1-abc", "version": 1, "estado": almacen.VERIFICANDO, "plataforma": "tiktok",
                   "nicho": "tio_yolu", "verificar_en": "2026-01-01T00:00:00+00:00"})
    pedidas = []
    monkeypatch.setattr(almacen, "pedir_recuperacion", lambda eid, modo="recuperar": pedidas.append((eid, modo)))
    api.handler({"accion": "consultar", "ids": ["pub1-abc"]})
    api.handler({"accion": "consultar", "ids": ["pub1-abc"]})
    assert pedidas == [("pub1-abc", "verificar")]   # una sola vez


def test_youtube_publica_desde_aws(aws, requests_mock):
    api.handler({"accion": "app", "plataforma": "youtube", "datos": {"client_id": "CID", "client_secret": "CS"}})
    api.handler({"accion": "cuenta", "plataforma": "youtube", "nicho": "tio_yolu", "datos": {
        "access_token": "YT-AT", "refresh_token": "YT-RT", "conexion": "2026-12-01T10:00:00-05:00",
        "access_vence": (datetime.now(LIMA) + timedelta(minutes=50)).isoformat()}})
    subir_video("pub1-abc")
    meta = {"titulo": "Tío Yolu", "descripcion": "d #Shorts", "tags": ["tio yolu"]}
    api.handler({"accion": "encargar", "encargo": encargo(plataforma="youtube", metadatos=json.dumps(meta))})
    sesion = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=XYZ"
    requests_mock.post(f"{youtube.UPLOAD}/videos", headers={"Location": sesion}, status_code=200)
    requests_mock.put(sesion, status_code=201, json={"id": "VID1"})
    requests_mock.get(f"{youtube.API}/videos", json={"items": [{"status": {"uploadStatus": "processed",
                                                                          "privacyStatus": "public"}}]})
    assert publicador.handler({"id": "pub1-abc", "version": 1}) == {"publicado": True}
    assert almacen.leer("pub1-abc")["publish_id"] == "VID1"


def test_pc_tiktok_a_remoto_lleva_secretos_y_al_volver_trae_el_token(pc, monkeypatch):
    conn, ej, cliente, video = pc
    monkeypatch.setattr(tiktok, "credenciales", lambda: {"client_key": "CK", "client_secret": "CS",
                                                        "redirect_uri": "x"})
    c = cuentas.conectar(conn, "tio_yolu", "real", plataforma="tiktok", tokens={
        "open_id": "OPEN1", "access_token": "AT-PC", "refresh_token": "RT-PC",
        "access_vence": (datetime.now(LIMA) + timedelta(hours=5)).isoformat()})
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    assert almacen.leer_app("tiktok") == {"client_key": "CK", "client_secret": "CS"}
    assert cuentas.obtener(conn, c["id"])["token_remoto"] == 1
    # AWS renueva (rota el refresh_token); la PC reinicia y vuelve a mandar su copia: no la pisa
    almacen.guardar_cuenta("tiktok", "tio_yolu", {**almacen.leer_cuenta("tiktok", "tio_yolu"),
                                                  "access_token": "AT-AWS", "refresh_token": "RT-AWS"})
    ej._tokens.clear()
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert almacen.leer_cuenta("tiktok", "tio_yolu")["refresh_token"] == "RT-AWS"
    # La PC no renueva un token que es de AWS
    from app.publicacion import motor
    vencida = {**cuentas.obtener(conn, c["id"]), "access_vence": VENCIDO}
    assert motor._asegurar_token(conn, vencida) is vencida
    # Vuelta a local: el token vigente vuelve a la PC y sale de AWS (CLIP-111)
    delegada.cambiar_ejecucion(conn, c["id"], "local")
    local = cuentas.obtener(conn, c["id"])
    assert (local["access_token"], local["refresh_token"], local["token_remoto"]) == ("AT-AWS", "RT-AWS", 0)
    assert almacen.leer_cuenta("tiktok", "tio_yolu") is None


def test_si_queda_algo_en_curso_el_token_vuelve_cuando_termina(pc, requests_mock):
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    pub = cola.encolar(conn, "20261206_1", "c1", "tio_yolu", str(video), "Título", plataforma="facebook")
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    p = cola.obtener(conn, pub["id"])
    # sale justo ahora (enviando) y la cuenta vuelve a local: el token sigue en AWS mientras tanto
    almacen.actualizar(p["remoto_id"], {"estado": almacen.ENVIANDO, "enviando_desde": almacen.iso(almacen.ahora())})
    delegada.cambiar_ejecucion(conn, c["id"], "local")
    assert almacen.leer_cuenta("facebook", "tio_yolu") is not None
    assert cuentas.obtener(conn, c["id"])["token_remoto"] == 1
    almacen.actualizar(p["remoto_id"], {"estado": almacen.TERMINADO, "resultado": "en_bandeja"})
    delegada.sincronizar(conn, cuentas.listar(conn), datetime.now(LIMA), lambda c, m: None)
    assert almacen.leer_cuenta("facebook", "tio_yolu") is None
    assert cuentas.obtener(conn, c["id"])["token_remoto"] == 0


# ── CLIP-180: un solo dueño por cliente ──────────────────────

class PorAlias:
    invoked_function_arn = "arn:aws:lambda:us-east-2:123456789012:function:clipeo-api:nube"


class SinAlias:
    invoked_function_arn = "arn:aws:lambda:us-east-2:123456789012:function:clipeo-api"


@pytest.fixture
def cerrado(aws):
    """Yolu ya pasó a la nube, con una publicación programada desde la PC."""
    subir_video("pub1-abc")
    guardar_token()
    api.handler({"accion": "encargar", "encargo": encargo()}, SinAlias())
    assert api.handler({"accion": "dueno", "nicho": "tio_yolu", "valor": "nube"}, SinAlias()) == {"ok": True, "dueno": "nube"}


CAMBIOS = [{"accion": "encargar", "encargo": encargo(version=2)}, {"accion": "encargar", "encargo": encargo(eid="pub2-xyz")},
           {"accion": "encargar", "encargo": encargo(version=2, nicho="franco_vidal")}, {"accion": "cancelar", "id": "pub1-abc"},
           {"accion": "subir", "id": "pub1-abc"}, {"accion": "devolver_cuenta", "plataforma": "facebook", "nicho": "tio_yolu"},
           {"accion": "cuenta", "plataforma": "facebook", "nicho": "tio_yolu", "datos": None}]


@pytest.mark.parametrize("cambio", CAMBIOS)
def test_cerrado_el_cliente_la_pc_no_cambia_nada(cerrado, cambio):
    antes = almacen.leer("pub1-abc")
    assert api.handler(cambio, SinAlias())["error"] == "otro_dueno"
    assert almacen.leer("pub1-abc") == antes and schedule("pub1-abc")
    assert almacen.leer_cuenta("facebook", "tio_yolu")["access_token"] == TOKEN and almacen.video_existe("pub1-abc")


@pytest.mark.parametrize("cambio", CAMBIOS + [{"accion": "app", "plataforma": "tiktok", "datos": {"client_key": "a", "client_secret": "b"}}])
def test_antes_del_pase_la_maquina_no_cambia_nada(aws, cambio):
    subir_video("pub1-abc")
    guardar_token()
    api.handler({"accion": "encargar", "encargo": encargo()})
    assert api.handler(cambio, PorAlias())["error"] == "otro_dueno"
    assert almacen.leer("pub1-abc")["version"] == 1


def test_despues_la_maquina_reprograma_sin_tener_el_video(cerrado):
    assert api.handler({"accion": "encargar", "encargo": encargo(version=2, duracion_s=None)}, PorAlias()) == {"ok": True}
    it = almacen.leer("pub1-abc")
    assert it["version"] == 2 and float(it["duracion_s"]) == 30.0
    assert api.handler({"accion": "cancelar", "id": "pub1-abc"}, PorAlias())["cancelado"] is True


def test_no_hay_vuelta_ni_se_cierra_desde_el_alias(aws):
    assert not api.handler({"accion": "dueno", "nicho": "tio_yolu", "valor": "nube"}, PorAlias())["ok"]
    assert api.handler({"accion": "dueno", "nicho": "tio_yolu"})["dueno"] == "pc"
    api.handler({"accion": "dueno", "nicho": "tio_yolu", "valor": "nube"})
    assert not api.handler({"accion": "dueno", "nicho": "tio_yolu", "valor": "pc"}, PorAlias())["ok"]
    assert api.handler({"accion": "dueno", "nicho": "tio_yolu"})["dueno"] == "nube"


def test_otros_clientes_siguen_en_la_pc(cerrado):
    subir_video("pub9-f")
    assert api.handler({"accion": "encargar", "encargo": encargo(eid="pub9-f", nicho="franco_vidal")}, SinAlias())["ok"]


def test_una_pc_desactualizada_no_pierde_ni_cambia_su_cola(pc, requests_mock):
    conn, ej, cliente, video = pc
    c = _cuenta_facebook(conn)
    delegada.cambiar_ejecucion(conn, c["id"], "remoto")
    cola.encolar(conn, "s1", "c1", "tio_yolu", str(video), "T", "x", plataforma="facebook")
    ahora = horarios.ahora()
    delegada.sincronizar(conn, cuentas.listar(conn), ahora, lambda *a: None)
    api.handler({"accion": "dueno", "nicho": "tio_yolu", "valor": "nube"})
    p = cola.listar(conn, plataforma="facebook")[0]
    cola.cancelar(conn, p["id"], "quitado en la PC")
    cola.encolar(conn, "s2", "c2", "tio_yolu", str(video), "T", "x", plataforma="facebook")
    dicho = []
    delegada.sincronizar(conn, cuentas.listar(conn), ahora, lambda cta, d: dicho.append(d))
    assert almacen.leer(p["remoto_id"])["estado"] == "programado" and "la nube maneja este cliente" in dicho[-1]


def test_la_maquina_llama_por_su_alias_y_sin_perfil(monkeypatch):
    visto = {}

    class Cliente:
        def invoke(self, **k):
            visto.update(k)
            return {"Payload": io.BytesIO(b"{}")}

    class Sesion:
        def __init__(self, profile_name=None, region_name=None):
            visto["perfil"] = profile_name

        def client(self, _):
            return Cliente()

    monkeypatch.setattr(boto3, "Session", Sesion)
    monkeypatch.setenv("PUBLICACION_AWS_ALIAS", "nube")
    remoto_aws.EjecutorAws()._llamar("salud")
    assert visto["Qualifier"] == "nube" and visto["perfil"] is None
    monkeypatch.delenv("PUBLICACION_AWS_ALIAS")
    visto.clear()
    remoto_aws.EjecutorAws()._llamar("salud")
    assert "Qualifier" not in visto and visto["perfil"]


def test_directos_cada_lado_solo_cambia_los_suyos(cerrado):
    from clipeo_nube import vigia
    yolu = {"nicho": "tio_yolu", "plataforma": "tiktok", "usuario": "yolu"}
    fritz = {"nicho": "zapatillas_peru", "plataforma": "tiktok", "usuario": "fritz"}
    leer = lambda: almacen.leer_json(almacen.PARAM_OBJETIVOS)  # noqa: E731
    api.handler({"accion": "directos", "objetivos": [yolu]}, PorAlias())
    api.handler({"accion": "directos", "objetivos": [yolu, fritz], "config": {"modo": "pc"}}, SinAlias())
    assert sorted((o["usuario"], o.get("dueno")) for o in leer()["objetivos"]) == [("fritz", None), ("yolu", "nube")]
    latido = leer()["latido"]
    api.handler({"accion": "directos", "objetivos": []}, PorAlias())
    assert [o["usuario"] for o in leer()["objetivos"]] == ["fritz"] and leer()["latido"] == latido and leer()["config"]["modo"] == "pc"
    api.handler({"accion": "directos", "objetivos": [yolu]}, PorAlias())
    assert api.handler({"accion": "directos_nube", "capturas": False}, SinAlias())["ajenas"] == ["tiktok:yolu"]
    vistos = []
    vigia.PAUSA_S, pausa = 0, vigia.PAUSA_S
    try:
        import pytest as _p
        with _p.MonkeyPatch.context() as mp:
            mp.setitem(vigia.CHEQUEOS, "tiktok", lambda u: True)
            mp.setattr(vigia, "grabar", lambda o, c: vistos.append(o["usuario"]) or "si")
            mp.setattr(vigia, "avisar", lambda *a: None)
            vigia.handler()
    finally:
        vigia.PAUSA_S = pausa
    assert vistos == ["yolu"]      # modo "solo PC": a Fritz lo graba la PC; Yolu ya no depende de ella


def test_los_videos_por_publicar_duran_mas_que_la_cola():
    texto = (RAIZ / "infra" / "aws" / "template.yaml").read_text(encoding="utf-8")
    regla = texto[texto.index("Id: borrar-videos-viejos"):texto.index("Id: borrar-directos-viejos")]
    assert "Prefix: videos/" in regla and "ExpirationInDays: 120" in regla
    assert "AutoPublishAlias: nube" in texto


# ── CLIP-180 (5B): la máquina se maneja sola ─────────────────

@pytest.fixture
def maquina(pc, monkeypatch):
    """La máquina, con Yolu ya pasado a la nube: llama por su alias y no tiene .env, solo su entorno."""
    from app.services import env_manager
    conn, ej, cliente, video = pc
    monkeypatch.setattr(env_manager, "ENV_PATH", video.parent / "no_hay.env")
    monkeypatch.setenv("PUBLICACION_AWS_ALIAS", "nube")
    llamadas = []

    def invoke(FunctionName, InvocationType, Payload, Qualifier=None):
        evento = json.loads(Payload)
        r = api.handler(evento, PorAlias() if Qualifier == "nube" else SinAlias())
        llamadas.append((evento["accion"], r.get("ok")))
        return {"StatusCode": 200, "Payload": io.BytesIO(json.dumps(r).encode())}
    monkeypatch.setattr(cliente, "invoke", invoke, raising=False)
    api.dueno("tio_yolu", "nube", "pc")
    return conn, ej, video, llamadas


def test_las_llaves_de_la_app_salen_del_entorno_y_vuelven_a_la_pagina(maquina, monkeypatch):
    for k, v in {"YOUTUBE_CLIENT_ID": "I", "YOUTUBE_CLIENT_SECRET": "S", "FACEBOOK_APP_ID": "A", "FACEBOOK_APP_SECRET": "S"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("FRONTEND_URL", "https://panel.example/")
    assert youtube.credenciales()["redirect_uri"] == "https://panel.example/api/publicaciones/cuentas/youtube/callback"
    assert facebook.credenciales()["redirect_uri"] == "https://panel.example/api/publicaciones/cuentas/facebook/callback"
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    assert youtube.credenciales()["redirect_uri"] == "http://localhost:8000/publicaciones/cuentas/youtube/callback"


def test_reconectar_desde_la_maquina_llega_a_aws_y_sigue_programando(maquina):
    conn, ej, video, llamadas = maquina
    almacen.guardar_cuenta("youtube", "tio_yolu", {"access_token": "VIEJO", "refresh_token": "R0", "conexion": "2026-12-01T10:00:00-05:00"})
    c = cuentas.conectar(conn, "tio_yolu", "real", plataforma="youtube", tokens={"open_id": "C", "access_token": "T1", "refresh_token": "R1"})
    cuentas.cambiar_ejecucion(conn, c["id"], "remoto")
    cola.encolar(conn, "s", "c1", "tio_yolu", str(video), "T", plataforma="youtube")
    cuentas.requiere_reconexion(conn, c["id"], "venció")
    momento = datetime.now(LIMA)
    assert not delegada.falta(conn, momento)      # sin permiso no hay nada que esperar: no retiene el apagado
    cuentas.conectar(conn, "tio_yolu", "real", plataforma="youtube", tokens={"open_id": "C", "access_token": "NUEVO", "refresh_token": "R2"})
    assert cuentas.obtener(conn, c["id"])["ejecucion"] == "remoto" and delegada.falta(conn, momento)
    delegada.sincronizar(conn, cuentas.listar(conn), momento, lambda c, m: None)
    assert almacen.leer_cuenta("youtube", "tio_yolu")["access_token"] == "NUEVO"
    assert not delegada.falta(conn, momento)
    assert "app" not in [a for a, _ in llamadas] and all(ok for _, ok in llamadas)


def test_falta_programar_ve_lo_reordenado_y_lo_quitado(maquina):
    conn, ej, video, _ = maquina
    c = _cuenta_facebook(conn)
    cuentas.cambiar_ejecucion(conn, c["id"], "remoto")
    pubs = [cola.encolar(conn, "s", f"c{i}", "tio_yolu", str(video), "T", plataforma="facebook") for i in range(3)]
    momento = datetime.now(LIMA)
    sincroniza = lambda: delegada.sincronizar(conn, cuentas.listar(conn), momento, lambda c, m: None)  # noqa: E731
    sincroniza()
    assert not delegada.falta(conn, momento)
    cuentas.cambiar_horarios(conn, c["id"], "9,13")
    assert delegada.falta(conn, momento)
    sincroniza()
    assert not delegada.falta(conn, momento)
    cola.cancelar(conn, pubs[2]["id"], "quitado")
    assert delegada.falta(conn, momento)
    sincroniza()
    assert not delegada.falta(conn, momento)


def test_si_aws_rechaza_la_cuenta_no_se_da_por_enviada(maquina):
    conn, ej, _, _ = maquina
    c = cuentas.conectar(conn, "zapatillas_peru", "real", plataforma="facebook", tokens={"open_id": "P", "access_token": "T"})
    with pytest.raises(remoto.RemotoNoDisponible, match="todavía lo maneja la PC"):
        ej.guardar_cuenta(c)
    assert not ej._tokens


def test_el_pase_deja_lo_necesario_para_reconectar(pc, monkeypatch):
    _, ej, _, _ = pc
    monkeypatch.setattr(tiktok, "credenciales", lambda: {"client_key": "K", "client_secret": "S", "redirect_uri": "https://x.y/z"})
    monkeypatch.setattr(facebook, "credenciales", lambda: {"app_id": "A", "app_secret": "S", "redirect_uri": "http://localhost", "config_id": "C"})
    ej.copiar_app("tiktok")
    ej.copiar_app("facebook")
    assert almacen.leer_app("facebook") == {"app_id": "A", "app_secret": "S", "config_id": "C"}
    ej.guardar_app("tiktok")      # la revisión de cada 10 min manda solo los secretos: no borra la dirección
    assert almacen.leer_app("tiktok") == {"client_key": "K", "client_secret": "S", "redirect_uri": "https://x.y/z"}


def test_la_maquina_avisa_que_ya_tiene_el_directo_y_manda_sus_cuentas(maquina, monkeypatch):
    from app.directos import nube_maquina as nm
    _, ej, _, llamadas = maquina
    monkeypatch.setattr(remoto_aws, "EjecutorAws", lambda: ej)
    monkeypatch.setattr(nm, "_cuentas_enviadas", None)
    monkeypatch.setenv("DIRECTOS_TRAER", "tio_yolu")
    monkeypatch.setattr(nm.directos, "cuentas_activas", lambda: [("tio_yolu", {"plataforma": "tiktok", "usuario": "yolu"}),
                                                                 ("zapatillas_peru", {"plataforma": "tiktok", "usuario": "fritz"})])
    nm.enviar_cuentas()
    nm.enviar_cuentas()      # sin cambios no se repite
    assert llamadas == [("directos", True)]
    assert [o["usuario"] for o in almacen.leer_json(almacen.PARAM_OBJETIVOS)["objetivos"]] == ["yolu"]
    monkeypatch.delenv("PUBLICACION_AWS_ALIAS")      # antes del pase no manda nada
    assert not nm.avisar("directos", objetivos=[]) and len(llamadas) == 1
