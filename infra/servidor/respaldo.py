"""
respaldo.py — CLIP-174: copia diaria de los datos de Clipeo en S3, y cómo recuperarla.

    python infra/servidor/respaldo.py hacer               # lo corre systemd cada hora y al apagar; sin cambios, no sube nada
    python infra/servidor/respaldo.py lista
    python infra/servidor/respaldo.py restaurar [FECHA]   # con el panel detenido; sin fecha, la última

Entra: la base, lo que hay en `data/` y `stream_data/` en texto (sesiones, transcripciones, métricas) y todo archivo del proyecto
cambiado o nuevo respecto de git (contexto, correcciones, clientes). No entran videos, llaves ni `.env`.
Queda una copia por día durante 30 días. La base lleva los permisos de las cuentas conectadas: el cubo es privado y cifrado.
Si una copia falla, avisa por correo (una vez al día).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

RAIZ = Path(os.environ.get("CLIPEO_RAIZ") or Path(__file__).resolve().parents[2])
REGION, PREFIJO = "us-east-2", "diario/"
BASE = "data/publicacion.db"
TEXTO = {".json", ".jsonl", ".yaml", ".yml", ".csv", ".txt", ".md", ".srt"}
FUERA = {"data/pruebas", "data/papelera", "data/antes_de_restaurar.tar.gz", "data/respaldo.json", "data/respaldo_aviso.txt",
         f"{BASE}-wal", f"{BASE}-shm", f"{BASE}.anterior"}
MAXIMO = 10 * 1024 * 1024


def _archivos() -> list[str]:
    """Rutas relativas a la raíz, sin la base (que se copia aparte)."""
    elegidos: set[str] = set()
    for carpeta in ("data", "stream_data"):
        for raiz, dirs, nombres in os.walk(RAIZ / carpeta):
            rel = Path(raiz).relative_to(RAIZ).as_posix()
            dirs[:] = [d for d in dirs if f"{rel}/{d}" not in FUERA]
            elegidos |= {f"{rel}/{n}" for n in nombres if Path(n).suffix.lower() in TEXTO}
    git = subprocess.run(["git", "-C", str(RAIZ), "ls-files", "-z", "--modified", "--others", "--exclude-standard"],
                         capture_output=True, check=True, timeout=60)
    elegidos |= {r for r in git.stdout.decode("utf-8").split("\0") if r and not r.endswith((".dump", ".log"))}
    buenos = []
    for r in sorted(elegidos - FUERA - {BASE}):
        p = RAIZ / r
        if p.is_symlink() or not p.is_file():
            continue
        if p.stat().st_size > MAXIMO:
            print(f"Fuera por tamaño: {r}")
            continue
        buenos.append(r)
    return buenos


def _revisar_base(ruta: Path) -> None:
    con = sqlite3.connect(ruta)
    try:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("la base está dañada")
    finally:
        con.close()


def huella() -> str:
    """Cambia si cambió algún dato. Solo mira tamaños y fechas: así la revisión de cada hora casi no gasta procesador."""
    h = hashlib.sha256()
    for r in [BASE, f"{BASE}-wal", *_archivos()]:
        try:
            st = (RAIZ / r).stat()
        except FileNotFoundError:
            continue
        h.update(f"{r}|{st.st_size}|{st.st_mtime_ns}\n".encode("utf-8"))
    return h.hexdigest()


def empacar(destino: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(destino, "w:gz", compresslevel=6) as tar:
        base = RAIZ / BASE
        if base.exists():
            copia = Path(tmp) / "base.db"
            origen, foto = sqlite3.connect(base, timeout=30), sqlite3.connect(copia)
            try:
                origen.backup(foto)      # foto coherente aunque el panel esté escribiendo
            finally:
                foto.close()
                origen.close()
            _revisar_base(copia)
            tar.add(copia, arcname=BASE)
        for r in _archivos():
            try:
                tar.add(RAIZ / r, arcname=r, recursive=False)
            except FileNotFoundError:        # lo borraron entre la lista y la copia
                continue


def desempacar(paquete: Path) -> int:
    """Devuelve los datos a su sitio. Antes guarda lo que había en data/antes_de_restaurar.tar.gz."""
    with tempfile.TemporaryDirectory(dir=RAIZ / "data") as tmp:
        with tarfile.open(paquete) as tar:
            tar.extractall(tmp, filter="data")      # no deja escribir fuera de la carpeta
        nueva = Path(tmp) / BASE
        if nueva.exists():
            _revisar_base(nueva)
        try:
            empacar(RAIZ / "data" / "antes_de_restaurar.tar.gz")
        except Exception as e:  # noqa: BLE001 — con la base dañada es justo cuando hace falta restaurar
            print(f"No se pudo guardar lo que había ({type(e).__name__}); la base dañada queda en {BASE}.anterior")
        base = RAIZ / BASE
        if nueva.exists():
            for fin in ("-wal", "-shm"):
                Path(f"{base}{fin}").unlink(missing_ok=True)
            if base.exists():
                os.replace(base, f"{base}.anterior")
        n = 0
        for p in sorted(Path(tmp).rglob("*")):
            if p.is_file():
                destino = RAIZ / p.relative_to(tmp)
                destino.parent.mkdir(parents=True, exist_ok=True)
                os.replace(p, destino)
                n += 1
    return n


def _aws(servicio: str):
    import boto3
    return boto3.client(servicio, region_name=REGION)


def _cubo() -> str:
    return f"clipeo-respaldos-{_aws('sts').get_caller_identity()['Account']}"


def hacer() -> None:
    marca = RAIZ / "data" / "respaldo.json"
    antes = json.loads(marca.read_text(encoding="utf-8")) if marca.exists() else {}
    hoy = dt.date.today().isoformat()
    actual = huella()      # antes de empacar: lo que cambie mientras tanto entra en la siguiente
    if antes.get("huella") == actual:
        print(f"Sin cambios desde la copia del {antes['fecha']}")
        return
    with tempfile.TemporaryDirectory() as tmp:
        paquete = Path(tmp) / "clipeo.tar.gz"
        empacar(paquete)
        _aws("s3").upload_file(str(paquete), _cubo(), f"{PREFIJO}{hoy}.tar.gz")
        marca.write_text(json.dumps({"fecha": hoy, "huella": actual}), encoding="utf-8")
        print(f"Copia del {hoy}: {paquete.stat().st_size / 1e6:.1f} MB")


def _avisar(error: Exception) -> None:
    marca = RAIZ / "data" / "respaldo_aviso.txt"
    hoy = dt.date.today().isoformat()
    if marca.exists() and marca.read_text(encoding="utf-8") == hoy:
        return
    cuenta = _aws("sts").get_caller_identity()["Account"]
    _aws("sns").publish(TopicArn=f"arn:aws:sns:{REGION}:{cuenta}:clipeo-alertas", Subject="Clipeo: fallo la copia de respaldo",
                        Message=f"La copia de respaldo de la nube fallo hoy ({type(error).__name__}). Las copias anteriores siguen guardadas.")
    marca.write_text(hoy, encoding="utf-8")


def fechas() -> list[str]:
    r = _aws("s3").list_objects_v2(Bucket=_cubo(), Prefix=PREFIJO)
    return sorted(o["Key"].removeprefix(PREFIJO).removesuffix(".tar.gz") for o in r.get("Contents", []))


def restaurar(fecha: str | None) -> None:
    disponibles = fechas()
    if not disponibles or (fecha and fecha not in disponibles):
        sys.exit("No hay una copia de ese día." if disponibles else "Todavía no hay copias.")
    fecha = fecha or disponibles[-1]
    with tempfile.TemporaryDirectory() as tmp:
        paquete = Path(tmp) / "clipeo.tar.gz"
        _aws("s3").download_file(_cubo(), f"{PREFIJO}{fecha}.tar.gz", str(paquete))
        n = desempacar(paquete)
    (RAIZ / "data" / "respaldo.json").unlink(missing_ok=True)
    print(f"Restaurada la copia del {fecha}: {n} archivos. Lo que había quedó en data/antes_de_restaurar.tar.gz")


def main() -> int:
    accion = sys.argv[1] if len(sys.argv) > 1 else ""
    if accion == "hacer":
        try:
            hacer()
        except Exception as e:  # noqa: BLE001 — una copia que falla en silencio es como no tenerla
            try:
                _avisar(e)
            except Exception as otro:  # noqa: BLE001
                print(f"Tampoco se pudo avisar ({type(otro).__name__})")
            raise
    elif accion == "lista":
        print("\n".join(fechas()) or "Todavía no hay copias.")
    elif accion == "restaurar":
        restaurar(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
