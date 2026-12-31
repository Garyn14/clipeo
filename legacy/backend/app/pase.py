"""
pase.py — CLIP-180: pasa un cliente de la PC a la nube, una sola vez y de ida. Desde legacy/backend:

    python -m app.pase revisar  tio_yolu                  # en la PC: qué se llevaría y qué lo impide. No cambia nada
    python -m app.pase enviar   tio_yolu --ensayo         # en la PC: arma el paquete, sin cerrar al cliente
    python -m app.pase enviar   tio_yolu                  # en la PC: AWS deja de aceptarle cambios a la PC, y arma el paquete
    python -m app.pase recibir  PAQUETE --ensayo          # en la máquina: todo sobre copias, e informa
    python -m app.pase recibir  PAQUETE                   # en la máquina, con el panel detenido
    python -m app.pase comparar tio_yolu                  # ¿la cola y lo programado en AWS dicen lo mismo?

- **Viajan:** la cola con su historial, los textos de las sesiones y lo aprendido del cliente. No viajan llaves ni videos: AWS ya
  tiene el video de cada publicación programada.
- **Lo programado sigue igual:** conserva su identificador y su hora. Aquí no se encarga, cancela ni publica nada.
- **Repetidos:** lo que la nube aprobó y ya venía de la PC (misma hora real del directo) sale de la cola de la nube.
- **Se puede repetir:** lo ya recibido se reconoce y no se duplica. Antes de cambiar algo se guarda una copia en `data/`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from app.directos import nube_maquina, vigilante
from app.paths import PROJECT_ROOT, STREAM_DATA
from app.publicacion import cola, db
from captura import directos
from investigacion.repetidos import _dict, _seg, entradas_contenido

RAIZ = PROJECT_ROOT.parent
TEXTO = {".json", ".jsonl", ".yaml", ".yml", ".csv", ".txt", ".md", ".srt"}
CERRADA = "Este cliente se maneja en la nube"
SIN_LLAVES = dict.fromkeys(("access_token", "access_vence", "refresh_token", "refresh_vence"))
SIN_PROCESO = dict.fromkeys(("proceso_pid", "proceso_inicio", "sesion_subida"))
_SESION = re.compile(r"(directo_.+_\d{8}_\d{6})_c(\d+)$")


class PaseError(RuntimeError):
    """El pase no puede seguir; no se cambió nada más."""


# ── En qué momento real pasó cada clip ───────────────────────

def momento(stream: Path, sesion: str, clip_id: str) -> tuple[str, float, float] | None:
    """(de dónde, inicio, fin) en segundos. Los directos se comparan por hora real; los videos, por enlace y minuto."""
    rango = _dict((entradas_contenido(stream / sesion).get(clip_id) or {}).get("rango_original"))
    ini, fin = _seg(rango.get("inicio")), _seg(rango.get("fin"))
    if ini is None or fin is None:
        return None
    m = _SESION.fullmatch(sesion)
    if not m:
        url = (directos.leer_json(stream / sesion / "pipeline_estado.json") or {}).get("url")
        return (str(url), ini, fin) if url else None
    cap = directos.leer_json(stream / m[1] / directos.ARCHIVO_ESTADO) or {}
    trozo = next((t for t in cap.get("trozos") or [] if t["id"] == f"trozo_{m[2][-3:]}"), None)
    if not trozo or not trozo.get("inicio"):
        return None
    base = datetime.fromisoformat(trozo["inicio"]).timestamp()
    return "directo", base + ini, base + fin


def se_pisan(a, b) -> bool:
    """El mismo momento: comparten más de la mitad del más corto."""
    if not a or not b or a[0] != b[0]:
        return False
    return min(a[2], b[2]) - max(a[1], b[1]) > 0.5 * min(a[2] - a[1], b[2] - b[1])


# ── En la PC ─────────────────────────────────────────────────

def _filas(conn, sql: str, *args) -> list[dict]:
    return [dict(f) for f in conn.execute(sql, args).fetchall()]


def leer_cola(conn, nicho: str) -> dict:
    cuentas = [{**c, **SIN_LLAVES, "id": None} for c in _filas(conn, "SELECT * FROM cuentas WHERE nicho = ?", nicho)]
    for c in cuentas:
        if c["motivo"] == CERRADA:      # un pase repetido: el cierre es solo de la PC
            c.update(estado="conectada", motivo=None, pausada_hasta=None)
    pubs = [{**p, **SIN_PROCESO} for p in _filas(conn, "SELECT * FROM publicaciones WHERE nicho = ? ORDER BY id", nicho)]
    eventos = _filas(conn, "SELECT e.* FROM eventos e JOIN publicaciones p ON p.id = e.publicacion_id WHERE p.nicho = ? ORDER BY e.id", nicho)
    return {"cuentas": cuentas, "publicaciones": pubs, "eventos": eventos}


def _capturas(stream: Path, nicho: str) -> dict[str, dict]:
    salida = {}
    for f in sorted(stream.glob(f"{directos.PREFIJO}*/{directos.ARCHIVO_ESTADO}")):
        cap = directos.leer_json(f) or {}
        if cap.get("nicho") == nicho:
            salida[f.parent.name] = {"trozos": [t["id"] for t in cap.get("trozos") or []],
                                     "marcas": directos.leer_json(f.parent / vigilante.ARCHIVO_PROCESADOS) or {}}
    return salida


def _sin_revisar(stream: Path, nicho: str) -> list[str]:
    salida = []
    for f in sorted(stream.glob("*/pipeline_estado.json")):
        e = directos.leer_json(f) or {}
        if e.get("config") == nicho and ((e.get("pasos") or {}).get("fin") or {}).get("estado") != "ok":
            salida.append(f.parent.name)
    return salida


def revisar(nicho: str) -> dict:
    """{"impide": [...], "avisos": [...], "cola": ..., "capturas": ...}. Solo lee."""
    from app.services import pipeline_runner
    with closing(db.conectar()) as conn:
        datos = leer_cola(conn, nicho)
    impide, avisos = [], []
    if not datos["cuentas"]:
        impide.append("ese cliente no tiene cuentas conectadas")
    impide += [f"{c['plataforma']} no publica desde AWS" for c in datos["cuentas"] if c["ejecucion"] != "remoto"]
    faltan = [p for p in datos["publicaciones"] if p["estado"] in ("en_cola", "enviando", "error")]
    if faltan:      # su video solo está en la PC
        impide.append(f"{len(faltan)} publicaciones no están programadas en AWS (en cola, enviándose o con error)")
    vivas = [s for s in pipeline_runner.sesiones_activas()
             if (directos.leer_json(STREAM_DATA / s / "pipeline_estado.json") or {}).get("config", nicho) == nicho]
    if vivas:
        impide.append(f"se está procesando: {', '.join(vivas)}")
    pendientes = _sin_revisar(STREAM_DATA, nicho)
    if pendientes:
        avisos.append(f"{len(pendientes)} sesiones sin terminar de revisar se quedan en la PC: {', '.join(pendientes)}")
    capturas = _capturas(STREAM_DATA, nicho)
    enteros = [n for n, c in capturas.items() if c["trozos"] and not set(c["trozos"]) & set(c["marcas"])]
    if enteros:
        avisos.append(f"{len(enteros)} directos sin procesar en la PC; los de más de 7 días ya no están en AWS: {', '.join(enteros)}")
    a_medias = [n for n, c in capturas.items() if set(c["trozos"]) & set(c["marcas"]) and set(c["trozos"]) - set(c["marcas"])]
    if a_medias:
        avisos.append(f"{len(a_medias)} directos procesados a medias en la PC: {', '.join(a_medias)}")
    return {"impide": impide, "avisos": avisos, "cola": datos, "capturas": capturas}


def _archivos(nicho: str, sesiones: set[str]) -> dict[str, Path]:
    """{ruta dentro del paquete: archivo}. Solo texto."""
    salida = {}
    for s in sorted(sesiones):
        for f in (STREAM_DATA / s).rglob("*"):
            if f.is_file() and f.suffix.lower() in TEXTO:
                salida[f"sesiones/{f.relative_to(STREAM_DATA).as_posix()}"] = f
    propia = PROJECT_ROOT / "investigacion" / nicho
    elegidos = {f for f in propia.rglob("*") if f.is_file()}
    git = subprocess.run(["git", "-C", str(RAIZ), "ls-files", "-z", "--modified", "--others", "--exclude-standard", "legacy"],
                         capture_output=True, check=True, timeout=60).stdout.decode("utf-8")
    elegidos |= {RAIZ / r for r in git.split("\0") if nicho in r}      # contexto y eventos que no se han subido
    for f in sorted(elegidos):
        if f.is_file() and f.suffix.lower() in TEXTO:
            salida[f"repo/{f.relative_to(RAIZ).as_posix()}"] = f
    return salida


def _llamar_aws(accion: str, **datos) -> dict:
    from app.publicacion.remoto_aws import EjecutorAws
    return EjecutorAws()._llamar(accion, **datos)


def _copiar_apps(plataformas: set[str]) -> None:
    """Para reconectar una cuenta desde la nube. Antes de cerrar: si falta un dato, el pase no empieza."""
    from app.publicacion.remoto_aws import EjecutorAws
    for p in sorted(plataformas):
        try:
            EjecutorAws().copiar_app(p)
        except ValueError as e:
            raise PaseError(str(e)) from e


def cerrar(nicho: str) -> None:
    r = _llamar_aws("dueno", nicho=nicho, valor="nube")
    if r.get("dueno") != "nube":
        raise PaseError(f"AWS no cerró al cliente: {r.get('mensaje') or r.get('error')}")


def enviar(nicho: str, destino: Path, ensayo: bool = False) -> dict:
    """Arma el paquete. Sin ensayo, primero cierra al cliente en AWS: desde ahí la PC ya no puede cambiar su cola."""
    r = revisar(nicho)
    if r["impide"]:
        raise PaseError("; ".join(r["impide"]))
    if not ensayo:
        _copiar_apps({c["plataforma"] for c in r["cola"]["cuentas"]})
        cerrar(nicho)
        r = revisar(nicho)      # lo que haya cambiado hasta el cierre
        if r["impide"]:
            raise PaseError("el cliente ya quedó cerrado en AWS y lo programado sigue saliendo, pero falta: " + "; ".join(r["impide"]))
        with closing(db.conectar()) as conn:
            conn.execute("UPDATE cuentas SET estado = 'pausada', motivo = ?, pausada_hasta = NULL WHERE nicho = ?", (CERRADA, nicho))
    vigentes = {(p["session_id"], p["clip_id"]) for p in r["cola"]["publicaciones"] if p["estado"] != "cancelado"}
    momentos = {f"{s}/{c}": momento(STREAM_DATA, s, c) for s, c in sorted(vigentes)}
    carga = {"nicho": nicho, "hecho": datetime.now().isoformat(timespec="seconds"), "ensayo": ensayo, "momentos": momentos,
             "capturas": r["capturas"], **r["cola"]}
    archivos = _archivos(nicho, {s for s, _ in vigentes})
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(parcial, "w:gz", compresslevel=6) as tar:
        (Path(tmp) / "pase.json").write_text(json.dumps(carga, ensure_ascii=False), encoding="utf-8")
        tar.add(Path(tmp) / "pase.json", arcname="pase.json")
        for nombre, ruta in archivos.items():
            tar.add(ruta, arcname=nombre, recursive=False)
    os.replace(parcial, destino)
    return {"publicaciones": len(carga["publicaciones"]), "eventos": len(carga["eventos"]), "archivos": len(archivos),
            "MB": round(destino.stat().st_size / 1e6, 1), "sin_momento": sum(m is None for m in momentos.values()), "avisos": r["avisos"]}


# ── En la máquina ────────────────────────────────────────────

def _igual(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()


def _apartar(conn, stream: Path, raiz: Path, nicho: str, sesion: str) -> str:
    """La máquina procesó el mismo trozo que la PC: su sesión pasa de _c001 a _c9001. Repetible si se corta."""
    m = _SESION.fullmatch(sesion)
    if not m or len(m[2]) != 3:
        raise PaseError(f"las dos partes tienen la sesión {sesion} y no se puede renombrar")
    nueva = f"{m[1]}_c9{m[2]}"
    if (stream / nueva).exists():
        raise PaseError(f"ya existe {nueva}")
    nombre = re.compile(re.escape(sesion) + r"(?!\d)")
    propios = [f for f in (stream / sesion).rglob("*.json*") if f.is_file()]
    propios += [stream / m[1] / vigilante.ARCHIVO_PROCESADOS, *(raiz / "legacy" / "investigacion" / nicho).glob("*.jsonl")]
    for f in propios:
        if f.is_file():
            texto = f.read_text(encoding="utf-8")
            if nombre.search(texto):
                f.write_text(nombre.sub(nueva, texto), encoding="utf-8")
    for p in _filas(conn, "SELECT id, ruta_video FROM publicaciones WHERE session_id = ?", sesion):
        conn.execute("UPDATE publicaciones SET session_id = ?, ruta_video = ? WHERE id = ?", (nueva, nombre.sub(nueva, p["ruta_video"]), p["id"]))
    os.replace(stream / sesion, stream / nueva)
    return nueva


def _juntar_lineas(de_la_pc: Path, destino: Path) -> None:
    """Un .jsonl que creció en los dos lados: todo lo de la PC y, detrás, lo que solo tenía la máquina."""
    lineas = de_la_pc.read_text(encoding="utf-8").splitlines()
    vistas = set(lineas)
    if destino.exists():
        lineas += [x for x in destino.read_text(encoding="utf-8").splitlines() if x.strip() and x not in vistas]
    destino.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def _guardar_archivos(tmp: Path, stream: Path, raiz: Path) -> int:
    n = 0
    for f in sorted(tmp.rglob("*")):
        if not f.is_file() or f.name == "pase.json" and f.parent == tmp:
            continue
        rel = f.relative_to(tmp)
        if rel.parts[0] not in ("sesiones", "repo"):
            raise PaseError(f"el paquete trae algo inesperado: {rel.as_posix()}")
        destino = (stream if rel.parts[0] == "sesiones" else raiz).joinpath(*rel.parts[1:])
        destino.parent.mkdir(parents=True, exist_ok=True)
        if rel.parts[0] == "repo" and f.suffix == ".jsonl":
            _juntar_lineas(f, destino)
        else:
            shutil.copyfile(f, destino)
        n += 1
    return n


def _insertar(conn, tabla: str, fila: dict) -> int:
    columnas = {c["name"] for c in conn.execute(f"PRAGMA table_info({tabla})")} - {"id"}
    fila = {k: v for k, v in fila.items() if k in columnas}
    return conn.execute(f"INSERT INTO {tabla} ({', '.join(fila)}) VALUES ({', '.join('?' * len(fila))})", tuple(fila.values())).lastrowid


def _guardar_cola(conn, carga: dict, stream: Path) -> dict:
    """En una sola transacción: cuentas, publicaciones, historial y repetidos."""
    nicho, cuenta = carga["nicho"], {"nuevas": 0, "ya_estaban": 0, "repetidos": []}
    with db.transaccion(conn):
        existentes = {(p["plataforma"], p["session_id"], p["clip_id"]) for p in _filas(conn, "SELECT * FROM publicaciones WHERE nicho = ?", nicho)}
        de_la_pc = {(p["plataforma"], p["session_id"], p["clip_id"]) for p in carga["publicaciones"]}
        for c in carga["cuentas"]:
            conn.execute("DELETE FROM cuentas WHERE plataforma = ? AND nicho = ? AND access_token IS NULL", (c["plataforma"], nicho))
            _insertar(conn, "cuentas", {**c, "token_remoto": 1})
        nuevos = {}
        for p in carga["publicaciones"]:
            if (p["plataforma"], p["session_id"], p["clip_id"]) in existentes:
                cuenta["ya_estaban"] += 1
                continue
            nuevos[p["id"]] = _insertar(conn, "publicaciones", p)
            cuenta["nuevas"] += 1
        for e in carga["eventos"]:
            if e["publicacion_id"] in nuevos:
                _insertar(conn, "eventos", {**e, "publicacion_id": nuevos[e["publicacion_id"]], "cuenta_id": None})
        propias = [p for p in _filas(conn, "SELECT * FROM publicaciones WHERE nicho = ? AND estado = 'en_cola' ORDER BY orden", nicho)
                   if (p["plataforma"], p["session_id"], p["clip_id"]) not in de_la_pc]
        ultimo = max((p["orden"] for p in carga["publicaciones"]), default=0.0)
        for i, p in enumerate(propias, 1):
            aqui = momento(stream, p["session_id"], p["clip_id"])
            igual = next((k for k, m in carga["momentos"].items() if se_pisan(aqui, m)), None)
            if igual:
                cola._cambiar(conn, p, "cancelado", f"repetido: ya estaba en la cola de la PC ({igual})")
                cuenta["repetidos"].append(f"{p['plataforma']} {p['session_id']}/{p['clip_id']} = {igual}")
            else:      # lo aprobado en la nube va detrás de lo que ya esperaba
                conn.execute("UPDATE publicaciones SET orden = ? WHERE id = ?", (ultimo + i, p["id"]))
    return cuenta


def _no_reprocesar(stream: Path, capturas: dict) -> dict:
    """Los directos que la PC ya procesó no se procesan otra vez en la máquina."""
    traidos, marcados, a_medias = set(directos.leer_json(stream / nube_maquina.ARCHIVO_TRAIDOS) or []), 0, []
    for nombre, cap in capturas.items():
        hechos = set(cap["trozos"]) & set(cap["marcas"])
        if not hechos:
            continue
        if (stream / nombre / directos.ARCHIVO_ESTADO).exists():
            ruta = stream / nombre / vigilante.ARCHIVO_PROCESADOS
            marcas = directos.leer_json(ruta) or {}
            nuevas = {t: {"omitido": "se procesó en la PC", "ts": datetime.now().isoformat(timespec="seconds")} for t in hechos - set(marcas)}
            if nuevas:
                directos.escribir_json(ruta, {**marcas, **nuevas})
                marcados += len(nuevas)
        elif hechos == set(cap["trozos"]):
            traidos.add(nombre)
        else:
            a_medias.append(nombre)
    directos.escribir_json(stream / nube_maquina.ARCHIVO_TRAIDOS, sorted(traidos))
    return {"trozos_marcados": marcados, "a_medias": a_medias}


def _abrir_paquete(paquete: Path, tmp: Path) -> None:
    """Solo archivos normales y dentro de `tmp` (tarfile.extractall con filter no existe en Python 3.10)."""
    with tarfile.open(paquete) as tar:
        for m in tar:
            destino = (tmp / m.name).resolve()
            if not m.isfile() or not destino.is_relative_to(tmp.resolve()):
                raise PaseError(f"el paquete trae algo inesperado: {m.name}")
            destino.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(m) as origen, open(destino, "wb") as salida:
                shutil.copyfileobj(origen, salida)


def aplicar(paquete: Path, base: Path, stream: Path, raiz: Path) -> dict:
    with tempfile.TemporaryDirectory() as carpeta:
        tmp = Path(carpeta)
        _abrir_paquete(paquete, tmp)
        carga = json.loads((tmp / "pase.json").read_text(encoding="utf-8"))
        nicho, apartadas = carga["nicho"], []
        with closing(_abrir(base)) as conn:
            for d in sorted((tmp / "sesiones").glob("*")):
                propia = stream / d.name
                if propia.exists() and not _igual(d / "contenido_final.json", propia / "contenido_final.json"):
                    apartadas.append(_apartar(conn, stream, raiz, nicho, d.name))
            n = _guardar_archivos(tmp, stream, raiz)
            resultado = _guardar_cola(conn, carga, stream)
    return {"nicho": nicho, "archivos": n, "apartadas": apartadas, **resultado, **_no_reprocesar(stream, carga["capturas"])}


def _abrir(base: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(base), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return conn


def _foto(destino: Path) -> None:
    db.conectar().close()      # crea la base si es la primera vez
    with closing(_abrir(db.DB_PATH)) as origen, closing(sqlite3.connect(destino)) as copia:
        origen.backup(copia)


def _copiar_textos(origen: Path, destino: Path, patrones: list[str]) -> None:
    for patron in patrones:
        for f in origen.glob(patron):
            if f.is_file() and f.suffix.lower() in TEXTO:
                (destino / f.relative_to(origen)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, destino / f.relative_to(origen))


def recibir(paquete: Path, ensayo: bool = False) -> dict:
    with tarfile.open(paquete) as tar:
        carga = json.load(tar.extractfile("pase.json"))
    nicho = carga["nicho"]
    propios = ([f"directo_{nicho}_*/**/*", nube_maquina.ARCHIVO_TRAIDOS], [f"legacy/investigacion/{nicho}/*"])
    if ensayo:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "stream").mkdir()
            _foto(t / "base.db")
            _copiar_textos(STREAM_DATA, t / "stream", propios[0])
            _copiar_textos(RAIZ, t / "raiz", propios[1])
            r = aplicar(paquete, t / "base.db", t / "stream", t / "raiz")
            return {**r, "comparacion": comparar(nicho, t / "base.db")}
    if carga.get("ensayo"):
        raise PaseError("ese paquete es de un ensayo: la PC todavía manda sobre este cliente")
    copia = RAIZ / "data" / f"antes_del_pase_{datetime.now():%Y%m%d_%H%M%S_%f}"
    copia.mkdir(parents=True)
    _foto(copia / "base.db")
    _copiar_textos(STREAM_DATA, copia / "stream", propios[0])
    _copiar_textos(RAIZ, copia / "raiz", propios[1])
    r = aplicar(paquete, db.DB_PATH, STREAM_DATA, RAIZ)
    return {**r, "copia": copia.name, "comparacion": comparar(nicho, db.DB_PATH)}


# ── Contra AWS ───────────────────────────────────────────────

def comparar(nicho: str, base: Path | None = None, ejecutor=None) -> dict:
    """Cada publicación encargada debe seguir en AWS con la misma versión: la versión sube cada vez que cambia la hora."""
    from app.publicacion.remoto import CANCELADO
    from app.publicacion.remoto_aws import EjecutorAws
    with closing(_abrir(base or db.DB_PATH)) as conn:
        pubs = _filas(conn, "SELECT * FROM publicaciones WHERE nicho = ? AND remoto_pendiente = 1", nicho)
    estados = (ejecutor or EjecutorAws()).consultar([p["remoto_id"] for p in pubs])
    mal = []
    for p in pubs:
        e = estados.get(p["remoto_id"])
        if e is None or e.estado == CANCELADO or e.version != p["remoto_version"]:
            mal.append(f"{p['plataforma']} {p['session_id']}/{p['clip_id']}: " + ("no está en AWS" if e is None else f"{e.estado}, versión {e.version} y aquí {p['remoto_version']}"))
    return {"encargadas": len(pubs), "iguales": len(pubs) - len(mal), "distintas": mal}


def main(args: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ensayo = "--ensayo" in args
    args = [a for a in args if a != "--ensayo"]
    if len(args) != 2 or args[0] not in ("revisar", "enviar", "recibir", "comparar"):
        print(__doc__)
        return 2
    accion, valor = args
    try:
        if accion == "revisar":
            r = revisar(valor)
            estados: dict[str, int] = {}
            for p in r["cola"]["publicaciones"]:
                estados[p["estado"]] = estados.get(p["estado"], 0) + 1
            r = {"impide": r["impide"], "avisos": r["avisos"], "publicaciones": estados, "directos": len(r["capturas"])}
        elif accion == "enviar":
            r = enviar(valor, RAIZ / "data" / "pase" / f"{valor}{'_ensayo' if ensayo else ''}.tar.gz", ensayo)
        elif accion == "recibir":
            r = recibir(Path(valor).resolve(), ensayo)
        else:
            r = comparar(valor)
    except PaseError as e:
        print(f"No se hizo: {e}")
        return 1
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 1 if r.get("impide") or r.get("distintas") or (r.get("comparacion") or {}).get("distintas") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
