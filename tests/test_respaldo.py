"""CLIP-174: la copia de respaldo se puede recuperar, no lleva llaves y nunca falla en silencio."""

import importlib.util
import io
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not hasattr(tarfile, "data_filter") or not shutil.which("git"), reason="necesita tarfile con filtro y git")


def _base(p: Path, valor: str) -> None:
    con = sqlite3.connect(p)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE IF NOT EXISTS t (v)")
    con.execute("INSERT INTO t VALUES (?)", (valor,))
    con.commit()
    con.close()


def _valores(p: Path) -> list:
    con = sqlite3.connect(p)
    try:
        return [v for (v,) in con.execute("SELECT v FROM t ORDER BY rowid")]
    finally:
        con.close()


@pytest.fixture
def r(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@x", "-C", str(tmp_path), *a], check=True, capture_output=True)
    for d in ("data/pruebas", "stream_data/s1", "legacy/contexto"):
        (tmp_path / d).mkdir(parents=True)
    git("init", "-q")
    (tmp_path / ".gitignore").write_text("data/\nstream_data/\n.env\ncookies.txt\n", encoding="utf-8")
    (tmp_path / "legacy/contexto/a.yaml").write_text("viejo", encoding="utf-8")
    (tmp_path / "legacy/igual.py").write_text("codigo", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "x")
    for ruta, texto in {"legacy/contexto/a.yaml": "corregido", "legacy/contexto/ñandú.yaml": "nuevo", "stream_data/s1/clip.json": "{}",
                        "stream_data/s1/clip.mp4": "video", ".env": "LLAVE", "cookies.txt": "LLAVE", "data/pruebas/x.json": "{}"}.items():
        (tmp_path / ruta).write_text(texto, encoding="utf-8")
    _base(tmp_path / "data/publicacion.db", "uno")
    monkeypatch.setenv("CLIPEO_RAIZ", str(tmp_path))
    spec = importlib.util.spec_from_file_location("respaldo", RAIZ / "infra" / "servidor" / "respaldo.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.subidas, m.avisos, m.falla = {}, [], False

    class Aws:
        def get_caller_identity(self):
            return {"Account": "1"}

        def upload_file(self, origen, _cubo, clave):
            if m.falla:
                raise OSError("sin red")
            m.subidas[clave] = Path(origen).read_bytes()

        def download_file(self, _cubo, clave, destino):
            Path(destino).write_bytes(m.subidas[clave])

        def list_objects_v2(self, **_k):
            return {"Contents": [{"Key": k} for k in m.subidas]}

        def publish(self, **k):
            m.avisos.append(k["Message"])
    monkeypatch.setattr(m, "_aws", lambda _s: Aws())
    return m


def test_lleva_los_datos_y_no_las_llaves(r):
    r.hacer()
    (paquete,) = r.subidas.values()
    with tarfile.open(fileobj=io.BytesIO(paquete)) as tar:
        assert set(tar.getnames()) == {"data/publicacion.db", "legacy/contexto/a.yaml", "legacy/contexto/ñandú.yaml", "stream_data/s1/clip.json"}


def test_sin_cambios_no_sube_otra(r):
    r.hacer()
    r.subidas.clear()
    r.hacer()
    assert not r.subidas
    _base(r.RAIZ / "data/publicacion.db", "dos")
    r.hacer()
    assert r.subidas


def test_se_recupera_todo_y_lo_de_antes_se_guarda(r):
    r.hacer()
    _base(r.RAIZ / "data/publicacion.db", "error")
    (r.RAIZ / "stream_data/s1/clip.json").unlink()
    (r.RAIZ / "legacy/contexto/a.yaml").write_text("pisado", encoding="utf-8")
    r.restaurar(None)
    assert _valores(r.RAIZ / "data/publicacion.db") == ["uno"]
    assert (r.RAIZ / "stream_data/s1/clip.json").read_text(encoding="utf-8") == "{}"
    assert (r.RAIZ / "legacy/contexto/a.yaml").read_text(encoding="utf-8") == "corregido"
    with tarfile.open(r.RAIZ / "data/antes_de_restaurar.tar.gz") as tar:
        tar.extract("data/publicacion.db", r.RAIZ / "data/pruebas", filter="data")
    assert _valores(r.RAIZ / "data/pruebas/data/publicacion.db") == ["uno", "error"]


def test_se_recupera_con_la_base_perdida_o_danada(r):
    r.hacer()
    base = r.RAIZ / "data/publicacion.db"
    base.write_bytes(b"basura" * 500)
    r.restaurar(None)
    assert _valores(base) == ["uno"]
    base.unlink()
    r.restaurar(None)
    assert _valores(base) == ["uno"]


def test_una_copia_con_la_base_danada_no_reemplaza_a_la_buena(r, monkeypatch):
    r.hacer()
    buena = dict(r.subidas)
    (r.RAIZ / "data/publicacion.db").write_bytes(b"basura" * 500)
    monkeypatch.setattr(sys, "argv", ["respaldo.py", "hacer"])
    for _ in range(2):
        with pytest.raises(Exception):
            r.main()
    assert r.subidas == buena and len(r.avisos) == 1      # avisa, y una sola vez al día


def test_un_paquete_no_escribe_fuera(r, tmp_path):
    malo = tmp_path / "data" / "malo.tar.gz"
    with tarfile.open(malo, "w:gz") as tar:
        info = tarfile.TarInfo("../../fuera.txt")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(tarfile.TarError):
        r.desempacar(malo)
    assert _valores(r.RAIZ / "data/publicacion.db") == ["uno"]


def test_fecha_que_no_existe(r):
    r.hacer()
    with pytest.raises(SystemExit):
        r.restaurar("2020-01-01")
