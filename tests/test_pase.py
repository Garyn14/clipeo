"""CLIP-180: el pase de un cliente de la PC a la nube."""

import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "legacy" / "backend"), str(RAIZ / "legacy")]
os.environ["PUBLICACION_MOTOR"] = "0"
os.environ["DIRECTOS_MOTOR"] = "0"

from app import pase  # noqa: E402
from app.publicacion import cola, cuentas, db  # noqa: E402
from app.services import pipeline_runner  # noqa: E402

DIR = "directo_tio_yolu_yolu_20261230_100000"


def sesion(stream, nombre, clips, fin="ok", url="x", **extra):
    c = stream / nombre
    (c / "clips").mkdir(parents=True)
    (c / "contenido_final.json").write_text(json.dumps({"contenido": [
        {"clip_id": k, "rango_original": {"inicio": a, "fin": b}} for k, (a, b) in clips.items()]}))
    (c / "pipeline_estado.json").write_text(json.dumps({"config": "tio_yolu", "url": url, "pasos": {"fin": {"estado": fin}}, **extra}))
    for k in clips:
        (c / "clips" / f"{k}.mp4").write_bytes(b"video")
    return c


def captura(stream, nombre=DIR, marcas=("trozo_001",), trozos=2):
    c = stream / nombre
    c.mkdir(parents=True)
    (c / "captura_estado.json").write_text(json.dumps({"nicho": "tio_yolu", "origen": "nube", "trozos": [
        {"id": f"trozo_{i:03d}", "archivo": f"trozo_{i:03d}.mp4", "estado": "listo", "inicio": f"2026-12-30T1{i - 1}:00:00"} for i in range(1, trozos + 1)]}))
    (c / "procesados.json").write_text(json.dumps({t: {"sesion": f"{nombre}_c{t[-3:]}", "ts": "2026-12-30T12:00:00"} for t in marcas}))


class Lado:
    """La PC o la máquina: su base, sus sesiones y su copia del proyecto."""

    def __init__(self, tmp, mp, nombre):
        self.raiz, self.mp = tmp / nombre, mp
        self.stream, self.base = self.raiz / "stream_data", self.raiz / "data" / "publicacion.db"
        (self.raiz / "legacy" / "investigacion" / "tio_yolu").mkdir(parents=True)
        self.stream.mkdir()
        os.system(f'git init -q "{self.raiz}"')

    def usar(self):
        self.mp.setattr(pase, "RAIZ", self.raiz)
        self.mp.setattr(pase, "PROJECT_ROOT", self.raiz / "legacy")
        self.mp.setattr(pase, "STREAM_DATA", self.stream)
        self.mp.setattr(db, "DB_PATH", self.base)
        return db.conectar()

    def aprobar(self, ses, clip, plataforma="tiktok", encargada=None):
        conn = self.usar()
        p = cola.encolar(conn, ses, clip, "tio_yolu", str(self.stream / ses / "clips" / f"{clip}.mp4"), clip, plataforma=plataforma)
        if encargada:
            cola.reservar_remoto(conn, p["id"], encargada)
            cola.marcar_encargada(conn, p["id"], 1, "2027-01-05T10:00:00-05:00", "2027-01-05T10")
        conn.close()

    def cola(self):
        conn = self.usar()
        r = [(p["session_id"], p["clip_id"], p["estado"], p["remoto_id"]) for p in conn.execute("SELECT * FROM publicaciones ORDER BY orden")]
        conn.close()
        return r


@pytest.fixture
def e(tmp_path, monkeypatch):
    activas, aws = {}, {"dueno": "pc", "encargos": {}}
    monkeypatch.setattr(pipeline_runner, "sesiones_activas", lambda: activas)

    def llamar(accion, **d):
        assert accion == "dueno"
        aws["dueno"] = d["valor"]
        return {"ok": True, "dueno": "nube"}

    monkeypatch.setattr(pase, "_llamar_aws", llamar)
    from app.publicacion import remoto_aws
    aws["apps"] = []
    monkeypatch.setattr(remoto_aws.EjecutorAws, "copiar_app", lambda self, p: aws["apps"].append((p, aws["dueno"])))
    monkeypatch.setattr(remoto_aws.EjecutorAws, "consultar", lambda self, ids: {i: aws["encargos"][i] for i in ids if i in aws["encargos"]})
    pc, maq = Lado(tmp_path, monkeypatch, "pc"), Lado(tmp_path, monkeypatch, "maquina")
    captura(pc.stream)
    sesion(pc.stream, f"{DIR}_c001", {"clip_c001_01": ("00:10:00", "00:11:00"), "clip_c001_02": ("00:20:00", "00:20:30")})
    conn = pc.usar()
    for p in ("tiktok", "youtube"):
        c = cuentas.conectar(conn, "tio_yolu", "real", nombre="Yolu", plataforma=p, tokens={"open_id": "O", "access_token": "SECRETO", "refresh_token": "SECRETO2"})
        cuentas.cambiar_ejecucion(conn, c["id"], "remoto")
    cuentas.conectar(conn, "franco_vidal", "real", nombre="Franco")
    conn.close()
    for i, k in enumerate(("clip_c001_01", "clip_c001_02")):
        pc.aprobar(f"{DIR}_c001", k, encargada=f"pub{i}-a")
        aws["encargos"][f"pub{i}-a"] = SimpleNamespace(estado="programado", version=1)
    inv = "legacy/investigacion/tio_yolu/correcciones.jsonl"
    (pc.raiz / inv).write_text("vieja\nde la pc\n")
    (maq.raiz / inv).write_text(f'vieja\n{{"session_id": "{DIR}_c001", "clip_id": "clip_c001_01"}}\n')
    maq.usar().close()
    return SimpleNamespace(pc=pc, maq=maq, activas=activas, aws=aws, paquete=tmp_path / "p" / "yolu.tar.gz", inv=inv)


def enviar(e, ensayo=False):
    e.pc.usar().close()
    return pase.enviar("tio_yolu", e.paquete, ensayo)


def recibir(e, ensayo=False):
    e.maq.usar().close()
    return pase.recibir(e.paquete, ensayo)


def test_el_pase_completo_conserva_lo_programado(e):
    enviar(e)
    r = recibir(e)
    assert e.aws["apps"] == [("tiktok", "pc"), ("youtube", "pc")]      # antes de cerrar la PC
    assert e.aws["dueno"] == "nube" and r["nuevas"] == 2 and r["comparacion"] == {"encargadas": 2, "iguales": 2, "distintas": []}
    assert e.maq.cola() == [(f"{DIR}_c001", "clip_c001_01", "encargada", "pub0-a"), (f"{DIR}_c001", "clip_c001_02", "encargada", "pub1-a")]
    assert (e.maq.stream / f"{DIR}_c001" / "contenido_final.json").exists() and not list(e.maq.stream.rglob("*.mp4"))
    conn = e.maq.usar()
    assert [(c["nicho"], c["estado"], c["token_remoto"]) for c in cuentas.listar(conn)] == [("tio_yolu", "conectada", 1)] * 2
    pub = conn.execute("SELECT * FROM publicaciones ORDER BY id").fetchone()
    assert any("encargado al servicio remoto" in x["mensaje"] for x in cola.eventos(conn, pub["id"]))
    conn = e.pc.usar()
    assert {c["motivo"] for c in cuentas.listar(conn) if c["nicho"] == "tio_yolu"} == {pase.CERRADA}
    assert cuentas.por_nicho(conn, "franco_vidal")["estado"] == "conectada"


def test_ninguna_llave_viaja(e):
    enviar(e)
    import gzip
    assert b"SECRETO" not in gzip.decompress(e.paquete.read_bytes())


def test_el_ensayo_no_cambia_nada(e):
    def foto(lado):
        return {f.relative_to(lado.raiz).as_posix(): f.read_bytes() for f in lado.raiz.rglob("*") if f.is_file() and ".git" not in f.parts and "data" not in f.parts}, lado.cola()
    sesion(e.maq.stream, f"{DIR}_c001", {"clip_c001_01": ("00:05:00", "00:06:00")})
    antes = foto(e.pc), foto(e.maq)
    enviar(e, ensayo=True)
    assert recibir(e, ensayo=True)["nuevas"] == 2
    assert (foto(e.pc), foto(e.maq)) == antes and e.aws["dueno"] == "pc"
    with pytest.raises(pase.PaseError, match="ensayo"):
        recibir(e)


def test_mismo_directo_en_los_dos_lados_quita_repetidos_y_no_pisa_nada(e):
    captura(e.maq.stream)
    s = f"{DIR}_c001"
    sesion(e.maq.stream, s, {"clip_c001_01": ("00:19:55", "00:20:28"), "clip_c001_02": ("00:25:00", "00:25:40")})
    e.maq.aprobar(s, "clip_c001_01")
    e.maq.aprobar(s, "clip_c001_02")
    enviar(e)
    r = recibir(e)
    nueva = f"{DIR}_c9001"
    assert r["apartadas"] == [nueva] and r["repetidos"] == [f"tiktok {nueva}/clip_c001_01 = {s}/clip_c001_02"]
    assert (nueva, "clip_c001_01", "cancelado", None) in e.maq.cola()
    assert e.maq.cola()[-1] == (nueva, "clip_c001_02", "en_cola", None)      # detrás de lo de la PC
    conn = e.maq.usar()
    ruta = conn.execute("SELECT ruta_video FROM publicaciones WHERE estado = 'en_cola'").fetchone()[0]
    assert Path(ruta).read_bytes() == b"video"
    assert json.loads((e.maq.stream / DIR / "procesados.json").read_text())["trozo_001"]["sesion"] == nueva
    lineas = (e.maq.raiz / e.inv).read_text().splitlines()
    assert lineas[:2] == ["vieja", "de la pc"] and json.loads(lineas[2])["session_id"] == nueva and len(lineas) == 3


def test_sin_los_datos_de_las_apps_no_empieza(e, monkeypatch):
    from app.publicacion import remoto_aws

    def falta(self, p):
        raise ValueError("Faltan credenciales de TikTok")
    monkeypatch.setattr(remoto_aws.EjecutorAws, "copiar_app", falta)
    with pytest.raises(pase.PaseError, match="Faltan credenciales"):
        enviar(e)
    assert e.aws["dueno"] == "pc"


def test_repetirlo_no_duplica(e):
    captura(e.maq.stream)
    sesion(e.maq.stream, f"{DIR}_c001", {"clip_c001_01": ("00:25:00", "00:26:00")})
    enviar(e)
    recibir(e)
    antes = e.maq.cola(), (e.maq.raiz / e.inv).read_text()
    enviar(e)
    r = recibir(e)
    assert r["nuevas"] == 0 and r["ya_estaban"] == 2 and not r["apartadas"]
    assert (e.maq.cola(), (e.maq.raiz / e.inv).read_text()) == antes
    assert {c["estado"] for c in cuentas.listar(e.maq.usar())} == {"conectada"}


def test_si_se_corta_al_guardar_la_cola_se_repite_y_termina(e, monkeypatch):
    enviar(e)
    bien = pase._insertar
    monkeypatch.setattr(pase, "_insertar", lambda conn, tabla, fila: 1 / 0 if tabla == "eventos" else bien(conn, tabla, fila))
    with pytest.raises(ZeroDivisionError):
        recibir(e)
    assert e.maq.cola() == []
    monkeypatch.setattr(pase, "_insertar", bien)
    assert recibir(e)["nuevas"] == 2


@pytest.mark.parametrize("caso", ["en cola", "procesando", "local"])
def test_no_empieza_si_algo_solo_vive_en_la_pc(e, caso):
    if caso == "en cola":
        e.pc.aprobar(f"{DIR}_c001", "clip_c001_01", plataforma="youtube")
    elif caso == "procesando":
        e.activas[f"{DIR}_c002"] = "r"
    else:
        conn = e.pc.usar()
        cuentas.cambiar_ejecucion(conn, cuentas.por_nicho(conn, "tio_yolu", "youtube")["id"], "local")
    with pytest.raises(pase.PaseError):
        enviar(e)
    assert e.aws["dueno"] == "pc" and not e.paquete.exists()


def test_avisa_de_lo_que_se_queda_en_la_pc(e):
    sesion(e.pc.stream, f"{DIR}_c002", {}, fin="pendiente")
    captura(e.pc.stream, "directo_tio_yolu_yolu_20261231_100000", marcas=())
    e.pc.usar()
    avisos = " ".join(pase.revisar("tio_yolu")["avisos"])
    assert "1 sesiones sin terminar" in avisos and "1 directos sin procesar" in avisos and "1 directos procesados a medias" in avisos


def test_lo_que_ya_proceso_la_pc_no_se_procesa_otra_vez(e):
    entero = "directo_tio_yolu_yolu_20261229_100000"
    captura(e.pc.stream, entero, marcas=("trozo_001", "trozo_002"))
    captura(e.maq.stream, marcas=())
    enviar(e)
    r = recibir(e)
    marcas = json.loads((e.maq.stream / DIR / "procesados.json").read_text())
    assert marcas["trozo_001"]["omitido"] and "trozo_002" not in marcas and r["trozos_marcados"] == 1
    assert json.loads((e.maq.stream / "_traidos.json").read_text()) == [entero]


def test_descubre_si_aws_no_coincide(e):
    enviar(e)
    e.aws["encargos"]["pub0-a"].version = 2
    del e.aws["encargos"]["pub1-a"]
    r = recibir(e)["comparacion"]
    assert r["iguales"] == 0 and "versión 2 y aquí 1" in r["distintas"][0] and "no está en AWS" in r["distintas"][1]


def test_momentos(e):
    e.pc.usar()
    s = e.pc.stream
    sesion(s, "20261201_yt_abc", {"clip_c001_01": ("00:01:00", "00:02:00")}, url="https://youtu.be/abc")
    assert pase.momento(s, "20261201_yt_abc", "clip_c001_01") == ("https://youtu.be/abc", 60, 120)
    a = pase.momento(s, f"{DIR}_c001", "clip_c001_01")
    assert a[2] - a[1] == 60 and pase.momento(s, f"{DIR}_c001", "no") is None
    shutil.copytree(s / f"{DIR}_c001", s / f"{DIR}_c9001")
    assert pase.momento(s, f"{DIR}_c9001", "clip_c001_01") == a
    assert pase.se_pisan(("d", 0, 90), ("d", 71, 91)) and not pase.se_pisan(("d", 0, 90), ("d", 80, 100)) and not pase.se_pisan(a, None)
