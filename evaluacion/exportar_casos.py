"""
exportar_casos.py — Arma los casos de evaluación de un nicho con los datos del piloto.

Se ejecuta UNA VEZ en la laptop del operador, donde están las transcripciones (stream_data/ y
investigacion/<nicho>/muestra/, que no se suben al repo). Escribe evaluacion/casos/<nicho>.yaml
con fragmentos de texto (sin videos ni secretos), listo para subir.

Fuentes:
  - correcciones.jsonl: lo que el editor aprobó/editó (publicar) o descartó (no publicar).
  - muestra.jsonl + muestra/<id>/transcripcion.txt: clips de TikTok medidos; top y propia_top
    (rindieron muy por encima de su cuenta) = publicar, fondo = no publicar.

Uso (desde la raíz del repo):
    python -m evaluacion.exportar_casos zapatillas_peru
    python -m evaluacion.exportar_casos zapatillas_peru --origen "D:/ruta/al/proyecto/anterior"

--origen: carpeta donde están los datos locales que no se suben al repo (stream_data/ e
investigacion/<nicho>/muestra/). Las correcciones y muestra.jsonl se leen del repo (legacy/investigacion/).
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

from evaluacion import _legacy
from evaluacion import casos as casos_mod

MARGEN_SEGUNDOS = 30          # contexto alrededor del candidato (para A1/A2 en S2)
_LINEA = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\]")


def _a_segundos(ts: str) -> int:
    s = 0
    for p in str(ts).strip().split(":"):
        s = s * 60 + int(p)
    return s


def _mmss(segundos: int) -> str:
    h, r = divmod(int(segundos), 3600)
    m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def ventana(transcripcion: str, inicio: str, fin: str, margen: int = MARGEN_SEGUNDOS) -> str:
    """Líneas `[MM:SS] ...` entre inicio-margen y fin+margen."""
    desde, hasta = _a_segundos(inicio) - margen, _a_segundos(fin) + margen
    lineas = []
    for linea in transcripcion.splitlines():
        m = _LINEA.match(linea)
        if m and desde <= _a_segundos(m.group(1)) <= hasta:
            lineas.append(linea)
    return "\n".join(lineas)


def _leer_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _rango_de(item: dict) -> tuple[str | None, str | None]:
    """Inicio y fin del clip: claves directas, `rango` o `rango_original` (formato de las sesiones de v1_full)."""
    for fuente in (item, item.get("rango") or {}, item.get("rango_original") or {}):
        if isinstance(fuente, dict) and fuente.get("inicio") and fuente.get("fin"):
            return fuente["inicio"], fuente["fin"]
    return None, None


def _transcripcion_chunk(chunk_dir: Path) -> str | None:
    for nombre in ("transcripcion_enriquecida.txt", "transcripcion_completa.txt", "transcripcion_raw.txt"):
        p = chunk_dir / nombre
        if p.exists():
            return p.read_text(encoding="utf-8")
    return None


def _buscar_clip(session_dir: Path, clip_id: str) -> tuple[Path, dict] | None:
    """(chunk_file, item de contenido) del clip, con la misma numeración que usó el Agente 4
    (misma lógica que legacy/backend/app/services/clip_index.py, sin importar el backend)."""
    from core.clip_ids import asignar_clip_ids

    archivos = sorted((session_dir / "contenido_chunks").glob("*.json"))
    chunks = [(cf, _leer_json(cf).get("contenido", [])) for cf in archivos]
    contenido = dict(chunks)
    for cf, pos, cid in asignar_clip_ids(chunks, lambda it: it.get("publicar") or it.get("revision_descartado")):
        if cid == clip_id:
            return cf, contenido[cf][pos]
    return None


# CLIP-158: descartes que no dicen nada del momento (el clip se repitió o falló la edición): no son «no publicar».
_NO_ES_EL_MOMENTO = {"repetido", "mal_cortado", "mal_titulo"}
_TEXTO_NO_ES_EL_MOMENTO = re.compile(
    r"duplicad|repetid|t[ií]tulo|zoom|encuadr|cortad|\bcorto|fuera de tiempo|identificar persona", re.I)


def descarte_del_momento(r: dict) -> bool | None:
    """¿Se descartó porque el momento no sirve? True / False, o None si no se anotó la razón. Puro."""
    if r.get("motivo") in _NO_ES_EL_MOMENTO:
        return False
    if r.get("motivo") in ("sin_contexto", "aburrido"):
        return True
    razon = (r.get("razon") or "").strip()
    if not razon:
        return None
    return not _TEXTO_NO_ES_EL_MOMENTO.search(razon)


_TELEFONO = re.compile(r"(?<!\d)9(?:[ .-]?\d){8}(?!\d)")
_CORREO = re.compile(r"\S+@\S+\.\w+")


def cargar_ocultos(ruta: Path) -> dict[str, str]:
    """{nombre: reemplazo} de terceros que no deben salir en el repo (público). El archivo es local (data/)."""
    import yaml

    return (yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}) if ruta.exists() else {}


def ocultar_datos(caso: dict, ocultos: dict[str, str]) -> dict:
    """Quita teléfonos, correos y nombres de terceros de los textos del caso, y lo que va entre paréntesis en los
    hablantes (ahí A0 pone el nombre completo). Puro."""
    def limpiar(v):
        if isinstance(v, dict):
            return {k: limpiar(x) for k, x in v.items()}
        if isinstance(v, list):
            return [limpiar(x) for x in v]
        if not isinstance(v, str):
            return v
        for nombre in sorted(ocultos, key=len, reverse=True):
            v = re.sub(rf"(?<!\w){re.escape(nombre)}(?!\w)", ocultos[nombre], v, flags=re.I)
        return _CORREO.sub("[correo]", _TELEFONO.sub("[teléfono]", v))

    # Estos identifican el caso y llevan números largos: no se tocan.
    fijos = ("id", "fuente", "clave_correccion", "video_id")
    nuevo = {k: v if k in fijos else limpiar(v) for k, v in caso.items()}
    for info in (nuevo.get("hablantes") or {}).values():
        if isinstance(info, dict) and info.get("nombre"):
            info["nombre"] = re.sub(r"\s*\([^)]*\)", "", info["nombre"]).strip()
    return nuevo


# Con qué se decide si la audiencia respondió (CLIP-158): solo TikTok (en YouTube la mediana de Yolu es de 73 vistas),
# medido cerca de los 7 días, y solo los resultados claros.
EDAD_MIN_DIAS, SUBE, BAJA, VISTAS_REPARTIDO = 5, 2.0, 0.5, 200


def resultados_claros(filas: list[dict]) -> list[dict]:
    """[{clave_correccion, video_id, outlier, titulo}] de los clips que rindieron ≥ 2x o ≤ 0,5x la mediana.
    Los que no llegan a 200 vistas quedan fuera: TikTok no los repartió, no se sabe si gustan. Puro."""
    por_clave: dict[str, dict] = {}
    for f in filas:
        if f.get("plataforma") != "tiktok" or f.get("vistas") is None or (f.get("edad_dias") or 0) < EDAD_MIN_DIAS:
            continue
        otra = por_clave.get(f["clave"])
        if otra is None or abs(f["edad_dias"] - 7) < abs(otra["edad_dias"] - 7):
            por_clave[f["clave"]] = f
    validas = [f for f in por_clave.values() if f["vistas"] >= VISTAS_REPARTIDO]
    if not validas:
        return []
    mediana = statistics.median(f["vistas"] for f in validas)
    salida = []
    for f in sorted(validas, key=lambda f: -f["vistas"]):
        x = f["vistas"] / mediana
        if x >= SUBE or x <= BAJA:
            salida.append({"clave_correccion": f["clave"], "video_id": (f.get("url") or "").rstrip("/").split("/")[-1],
                           "outlier": round(x, 2), "titulo": f.get("titulo") or ""})
    return salida


def seleccionar(casos: list[dict], medidos: set[str], sin_razon: set[str], aprobados: int) -> list[dict]:
    """El grupo corto: los clips con resultado claro, los descartes con razón sobre el momento y `aprobados`
    aprobaciones sin medir repartidas en el tiempo (para notar si el juez empieza a rechazar de más). Puro."""
    fijos = {c["id"] for c in casos if c["clave_correccion"] in medidos
             or (not c["esperado"]["publicar"] and c["clave_correccion"] not in sin_razon)}
    resto = [c["id"] for c in casos if c["esperado"]["publicar"] and c["id"] not in fijos]
    n = min(aprobados, len(resto))
    fijos |= {resto[i * len(resto) // n] for i in range(n)}
    return [c for c in casos if c["id"] in fijos]


def casos_de_correcciones(nicho: str, stream_data: Path) -> tuple[list[dict], list[str]]:
    from investigacion import comun

    archivo = comun.carpeta_nicho(nicho) / "correcciones.jsonl"
    if not archivo.exists():
        return [], [f"sin {archivo}"]
    casos, avisos = [], []
    registros = [json.loads(l) for l in archivo.read_text(encoding="utf-8").splitlines() if l.strip()]
    vistos: set[str] = set()
    for r in reversed(registros):                       # la última decisión sobre un clip manda
        clave = f"{r.get('session_id')}/{r.get('clip_id')}"
        if clave in vistos:
            continue
        vistos.add(clave)
        if r.get("accion") == "descartado" and descarte_del_momento(r) is False:
            continue                                    # CLIP-158: no dice nada del momento
        session_dir = stream_data / r["session_id"]
        encontrado = _buscar_clip(session_dir, r["clip_id"]) if session_dir.exists() else None
        if encontrado is None:
            avisos.append(f"{clave}: no está en {stream_data}")
            continue
        chunk_file, item = encontrado
        inicio, fin = _rango_de(item)
        texto = _transcripcion_chunk(session_dir / "chunks" / chunk_file.stem)
        if not (inicio and fin and texto):
            avisos.append(f"{clave}: sin rango o sin transcripción")
            continue
        meta = _leer_json(session_dir / "metadata.json")
        aprobado = r.get("accion") in ("aprobado", "editado")
        pico = (item.get("rango_original") or item.get("rango") or {}).get("pico_original") or {}
        hablantes = _leer_json(session_dir / "chunks" / chunk_file.stem / "speaker_map.json")
        j = r.get("juez") or {}
        casos.append({
            "id": f"{nicho[:2]}-corr-{len(casos) + 1:03d}",
            "nicho": nicho,
            "origen": "correccion",
            "fuente": f"correcciones.jsonl · {r['session_id']} · {r['clip_id']}",
            "clave_correccion": clave,
            "video": {"titulo": meta.get("title") or meta.get("fulltitle"),
                      "canal": meta.get("uploader") or meta.get("channel")},
            "candidato": {"inicio": inicio, "fin": fin},
            # Lo mismo que recibe el juez en producción (CLIP-29): pistas del detector y hablantes.
            **({"pico": {k: pico[k] for k in ("tipo", "en_juego") if pico.get(k)}} if pico else {}),
            **({"hablantes": hablantes} if hablantes else {}),
            "transcripcion": ventana(texto, inicio, fin),
            "esperado": {"publicar": aprobado, **({"tipo": j["tipo"]} if aprobado and j.get("tipo") else {})},
            "evidencia": f"{r.get('accion')} por el editor" + (f": {t}" if (t := comun.texto_descarte(r)) else ""),
        })
    return list(reversed(casos)), avisos


def casos_de_cobertura(nicho: str, stream_data: Path) -> tuple[list[dict], list[str]]:
    """Un caso por chunk con correcciones: transcripción completa + rangos aprobados y descartados."""
    from investigacion import comun

    archivo = comun.carpeta_nicho(nicho) / "correcciones.jsonl"
    if not archivo.exists():
        return [], []
    ultima: dict[str, dict] = {}
    for r in (json.loads(l) for l in archivo.read_text(encoding="utf-8").splitlines() if l.strip()):
        ultima[f"{r.get('session_id')}/{r.get('clip_id')}"] = r      # la última decisión manda
    por_chunk: dict[tuple, dict] = {}
    avisos = []
    for clave, r in ultima.items():
        session_dir = stream_data / r["session_id"]
        encontrado = _buscar_clip(session_dir, r["clip_id"]) if session_dir.exists() else None
        if encontrado is None:
            avisos.append(f"cobertura {clave}: no está en {stream_data}")
            continue
        chunk_file, item = encontrado
        inicio, fin = _rango_de(item)
        if not (inicio and fin):
            continue
        grupo = por_chunk.setdefault((r["session_id"], chunk_file.stem),
                                     {"session_dir": session_dir, "esperados": [], "descartados": []})
        destino = "esperados" if r.get("accion") in ("aprobado", "editado") else "descartados"
        grupo[destino].append({"inicio": inicio, "fin": fin, "clip_id": r["clip_id"]})
    casos = []
    for (sesion, chunk), g in sorted(por_chunk.items()):
        texto = _transcripcion_chunk(g["session_dir"] / "chunks" / chunk)
        if not texto or not g["esperados"]:
            avisos.append(f"cobertura {sesion}/{chunk}: sin transcripción o sin aprobados")
            continue
        casos.append({
            "id": f"{nicho[:2]}-cob-{len(casos) + 1:03d}",
            "nicho": nicho,
            "fuente": f"{sesion} · {chunk}",
            "transcripcion": texto,
            "esperados": g["esperados"],
            "descartados": g["descartados"],
        })
    return casos, avisos


def casos_de_muestra(nicho: str, dir_muestra: Path | None = None) -> tuple[list[dict], list[str]]:
    from investigacion import comun

    carpeta = comun.carpeta_nicho(nicho)
    dir_muestra = dir_muestra or carpeta / "muestra"
    archivo = carpeta / "muestra.jsonl"
    if not archivo.exists():
        return [], [f"sin {archivo}"]
    casos, avisos = [], []
    for fila in (json.loads(l) for l in archivo.read_text(encoding="utf-8").splitlines() if l.strip()):
        trans = dir_muestra / str(fila["id"]) / "transcripcion.txt"
        if not trans.exists():
            avisos.append(f"muestra {fila['id']}: sin transcripcion.txt")
            continue
        texto = trans.read_text(encoding="utf-8").strip()
        if not texto:
            avisos.append(f"muestra {fila['id']}: transcripción vacía")
            continue
        grupo = fila.get("grupo")
        casos.append({
            "id": f"{nicho[:2]}-mues-{len(casos) + 1:03d}",
            "nicho": nicho,
            "origen": "muestra",
            "fuente": f"muestra.jsonl · @{fila.get('cuenta')} · {fila['id']}",
            # Sin la descripción del clip: es el gancho que escribió el clipper y adelantaría la respuesta.
            "video": {"titulo": None, "canal": fila.get("universo")},
            "candidato": {"inicio": "00:00", "fin": _mmss(fila.get("duracion_s") or 60)},
            "transcripcion": texto,
            "esperado": {"publicar": grupo in ("top", "propia_top")},
            "evidencia": f"grupo {grupo} · outlier {fila.get('outlier')} · {fila.get('vistas')} vistas",
        })
    return casos, avisos


def _exportar_selectos(args) -> int:
    import yaml

    from investigacion import comun

    if not args.ocultar.exists():
        print(f"Falta {args.ocultar}: los casos van a un repo público. Créalo con los nombres a ocultar.")
        return 1

    def leer(nombre: str) -> list[dict]:
        texto = (comun.carpeta_nicho(args.nicho) / nombre).read_text(encoding="utf-8")
        return [json.loads(l) for l in texto.splitlines() if l.strip()]

    ultima = {f"{r.get('session_id')}/{r.get('clip_id')}": r for r in leer("correcciones.jsonl")}
    sin_razon = {k for k, r in ultima.items() if r.get("accion") == "descartado" and descarte_del_momento(r) is None}
    claros = resultados_claros(leer("metricas_publicados.jsonl"))
    todos, avisos = casos_de_correcciones(args.nicho, args.stream_data or (args.origen or _legacy.LEGACY) / "stream_data")
    casos = seleccionar(todos, {e["clave_correccion"] for e in claros}, sin_razon, args.selectos)
    for aviso in avisos:
        print(f"  ⚠ {aviso}")
    if not casos:
        print("No se pudo armar ningún caso.")
        return 1
    ocultos = cargar_ocultos(args.ocultar)
    casos = [ocultar_datos(c, ocultos) for c in casos]
    presentes = {c["clave_correccion"] for c in casos}
    claros = [ocultar_datos(e, ocultos) for e in claros if e["clave_correccion"] in presentes]
    casos_mod.guardar(casos, casos_mod.DIR_CASOS / f"{args.nicho}.yaml")
    (casos_mod.DIR_CASOS / f"{args.nicho}.audiencia.yaml").write_text(
        "# Resultado real en TikTok (vistas ÷ mediana, cerca de los 7 días). Lo genera exportar_casos --selectos (CLIP-158)\n"
        "# y lo aplica evaluacion/casos.py: >= 1 → debía publicarse.\n"
        + yaml.safe_dump(claros, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
    finales = casos_mod.cargar_nicho(args.nicho)
    buenos = sum(c["esperado"]["publicar"] for c in finales)
    print(f"[EXPORT] {len(finales)} casos de {len(todos)} posibles ({len(claros)} con resultado de TikTok) · "
          f"{buenos} publicar / {len(finales) - buenos} no publicar")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("nicho")
    ap.add_argument("--origen", type=Path, default=None,
                    help="raíz del proyecto donde se produjeron los clips (con stream_data/ e investigacion/)")
    ap.add_argument("--stream-data", type=Path, default=None,
                    help="carpeta de sesiones (default: <origen>/stream_data o legacy/stream_data)")
    ap.add_argument("--selectos", type=int, metavar="N", default=None,
                    help="grupo corto (CLIP-158): resultados claros de TikTok, descartes con razón y N aprobados")
    ap.add_argument("--memoria", type=Path, default=_legacy.LEGACY,
                    help="con --selectos: carpeta con investigacion/ de donde leer correcciones y métricas")
    ap.add_argument("--ocultar", type=Path, default=_legacy.RAIZ_REPO / "data" / "evaluacion" / "ocultar.yaml",
                    help="con --selectos: YAML local {nombre: reemplazo} de terceros que no deben salir en los casos")
    args = ap.parse_args(argv)
    if args.selectos is not None:
        from investigacion import comun
        antes, comun.RAIZ = comun.RAIZ, args.memoria.resolve()
        try:
            return _exportar_selectos(args)
        finally:
            comun.RAIZ = antes

    base = args.origen or _legacy.LEGACY
    if args.stream_data is None:
        args.stream_data = base / "stream_data"
    dir_muestra = base / "investigacion" / args.nicho / "muestra"
    print(f"[EXPORT] Sesiones: {args.stream_data} · transcripciones de la muestra: {dir_muestra}")

    from evaluacion import cobertura

    corr, avisos_c = casos_de_correcciones(args.nicho, args.stream_data)
    cob, avisos_cob = casos_de_cobertura(args.nicho, args.stream_data)
    mues, avisos_m = casos_de_muestra(args.nicho, dir_muestra)
    todos = corr + mues
    for aviso in avisos_c + avisos_m + avisos_cob:
        print(f"  ⚠ {aviso}")
    if not todos:
        print("No se pudo armar ningún caso.")
        return 1
    salida = casos_mod.DIR_CASOS / f"{args.nicho}.yaml"
    casos_mod.guardar(todos, salida)
    buenos = sum(1 for c in todos if c["esperado"]["publicar"])
    print(f"[EXPORT] {len(todos)} casos ({len(corr)} de correcciones, {len(mues)} de la muestra) · "
          f"{buenos} publicar / {len(todos) - buenos} no publicar → {salida}")
    if cob:
        salida_cob = cobertura.ruta_casos(args.nicho)
        cobertura.guardar(cob, salida_cob)
        print(f"[EXPORT] {len(cob)} caso(s) de cobertura (chunks completos) → {salida_cob}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
