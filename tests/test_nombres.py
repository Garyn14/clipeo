"""CLIP-173: un `import` borrado que todavía se usa no se nota hasta que esa línea corre. Aquí se revisa todo el proyecto."""

import builtins
import subprocess
import sys
import symtable
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SIEMPRE = set(dir(builtins)) | {"__file__", "__path__", "__annotations__"}


def sin_definir(codigo: str, nombre: str = "x.py") -> list[str]:
    """Nombres globales que se usan y nadie define en el archivo."""
    modulo = symtable.symtable(codigo, nombre, "exec")
    definidos = {s.get_name() for s in modulo.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    todas, por_ver = [], [modulo]
    while por_ver:
        t = por_ver.pop()
        todas.append(t)
        por_ver += t.get_children()
    definidos |= {s.get_name() for t in todas for s in t.get_symbols() if s.is_declared_global() and s.is_assigned()}
    return sorted({f"{nombre}: {s.get_name()} (en {t.get_name()})" for t in todas for s in t.get_symbols()
                   if s.is_referenced() and (s.is_global() or t is modulo) and s.get_name() not in definidos | SIEMPRE})


def test_la_revision_encuentra_un_import_que_falta():
    assert sin_definir("def f(r):\n    return Path(r)\n") == ["x.py: Path (en f)"]
    assert sin_definir("from pathlib import Path\ndef f(r):\n    return [Path(x) for x in r]\n") == []


def test_ningun_archivo_usa_un_nombre_que_no_existe():
    archivos = subprocess.run(["git", "-C", str(RAIZ), "ls-files", "-z", "*.py"], capture_output=True, check=True).stdout.decode().split("\0")
    assert len(archivos) > 100
    assert [e for a in archivos if a for e in sin_definir((RAIZ / a).read_text(encoding="utf-8-sig"), a)] == []


def test_la_duracion_del_clip_se_mide_al_encargar(monkeypatch):
    sys.path[:0] = [str(RAIZ / "legacy" / "backend"), str(RAIZ / "legacy")]
    from app.publicacion import facebook, remoto_aws
    monkeypatch.setattr(facebook, "duracion_s", lambda ruta: 12.5 if isinstance(ruta, Path) else None)
    assert remoto_aws._duracion("clip.mp4") == 12.5
