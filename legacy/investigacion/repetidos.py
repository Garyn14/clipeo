"""
repetidos.py — CLIP-82: avisar en la revisión cuando un clip repite un momento ya aprobado del mismo cliente.

Contexto (S18): Franco Vidal repite el mismo discurso en cada directo de campaña ("35 millones en fiestas"); en la
primera tanda 8 de 19 aprobados eran del mismo tema y un clip salió dos veces. Publicar así hunde el alcance.

Cómo compara: cada clip es un texto = su título (líneas 1 y 2 + lo que está en juego según el juez) + lo que se dice
en su rango (de la transcripción del chunk). Se compara contra los clips **aprobados o editados** del mismo cliente en
los últimos DIAS_VENTANA días (correcciones.jsonl) con TF-IDF + coseno, sin librerías externas: las palabras que
aparecen en todos los clips del cliente ("franco", "vidal", "ate") pesan poco solas.

Es solo un aviso: no descarta nada.
"""

from __future__ import annotations

import ast
import json
import math
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from core import exclusion
from investigacion import comun

DIAS_VENTANA = 21
UMBRAL = 0.14           # calibrado con la tanda de Franco del 21-11: 19 de 19 bien (ver docs/tickets/CLIP-82.md)
PESO_TEMA = 3           # el título y "lo que está en juego" dicen el tema; la transcripción del rango trae ruido
MAX_PARECIDOS = 2

PARADAS = set("""
a al algo algun alguna algunas alguno algunos ante antes aqui asi aun bien cada como con contra cual cuando de del
desde donde dos el ella ellas ello ellos en entre era eran es esa esas ese eso esos esta estaba estado estamos estan
estar estas este esto estos fue fueron ha hace hacer han has hasta hay la las le les lo los mas me mi mis mucho muy
nada ni no nos nosotros o otra otras otro otros para pero poco por porque que quien se sea ser si sin sobre son su sus
tambien tan te tener tiene tienen todo todos tu tus un una uno unos usted va vamos van ya yo eh oe pe ahi aca bueno
entonces osea ok okey dice digo dijo voy vas ver todo toda todas gente cosa cosas
""".split())


# ── Texto de un clip ────────────────────────────────────────

def _seg(ts: str) -> float | None:
    partes = [p for p in str(ts or "").strip().split(":") if p != ""]
    try:
        valores = [float(p) for p in partes]
    except ValueError:
        return None
    total = 0.0
    for v in valores:
        total = total * 60 + v
    return total if valores else None


_LINEA = re.compile(r"^\[(\d{1,2}:\d{2}(?::\d{2})?)\][^:]*:\s*(.*)$")


def texto_rango(transcripcion: str, inicio: float, fin: float) -> str:
    """Lo que se dice entre `inicio` y `fin` (segundos) en una transcripción "[mm:ss] Hablante: texto". Puro."""
    salida = []
    for linea in transcripcion.splitlines():
        m = _LINEA.match(linea.strip())
        if not m:
            continue
        t = _seg(m.group(1))
        if t is not None and inicio <= t <= fin:
            salida.append(m.group(2).strip().strip('"'))
    return " ".join(salida)


def _dict(valor) -> dict:
    if isinstance(valor, dict):
        return valor
    try:
        d = ast.literal_eval(valor) if isinstance(valor, str) else None
    except (ValueError, SyntaxError):
        d = None
    return d if isinstance(d, dict) else {}


def entradas_contenido(session_dir: Path) -> dict[str, dict]:
    """{clip_id: entrada de contenido_final.json} de una sesión."""
    try:
        datos = json.loads((session_dir / "contenido_final.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    lista = datos.get("contenido") if isinstance(datos, dict) else datos
    return {e.get("clip_id"): e for e in lista or [] if isinstance(e, dict) and e.get("clip_id")}


def texto_clip(session_dir: Path, entrada: dict) -> str:
    juez = _dict(entrada.get("juez"))
    rango = _dict(entrada.get("rango_original"))
    tema = " ".join([entrada.get("texto_linea1") or "", entrada.get("texto_linea2") or "", juez.get("en_juego") or ""])
    partes = [tema] * PESO_TEMA
    m = re.match(r"clip_c(\d{3})_", entrada.get("clip_id") or "")
    inicio, fin = _seg(rango.get("inicio")), _seg(rango.get("fin"))
    if m and inicio is not None and fin is not None:
        carpeta = session_dir / "chunks" / f"chunk_{m.group(1)}"
        for nombre in ("transcripcion_enriquecida.txt", "transcripcion_completa.txt"):
            ruta = carpeta / nombre
            if ruta.exists():
                partes.append(texto_rango(ruta.read_text(encoding="utf-8", errors="replace"), inicio, fin))
                break
    return " ".join(p for p in partes if p)


# ── Comparación ─────────────────────────────────────────────

def palabras(texto: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9ñ]+", exclusion.normalizar(texto))
            if len(w) >= 3 and w not in PARADAS]


def vectores(textos: dict[str, str]) -> dict[str, dict[str, float]]:
    """TF-IDF (log) normalizado de cada texto. Puro."""
    conteos = {k: Counter(palabras(t)) for k, t in textos.items()}
    n = len(conteos) or 1
    df = Counter(w for c in conteos.values() for w in c)
    salida = {}
    for k, c in conteos.items():
        v = {w: (1 + math.log(f)) * math.log((1 + n) / (1 + df[w]) + 1) for w, f in c.items()}
        norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
        salida[k] = {w: x / norma for w, x in v.items()}
    return salida


def coseno(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())


# ── Lo aprobado del cliente ─────────────────────────────────

def aprobados(nicho: str, stream_data: Path, ahora: datetime | None = None, dias: int = DIAS_VENTANA) -> list[dict]:
    """Clips aprobados o editados del cliente en la ventana: [{session_id, clip_id, titulo, fecha, texto}]."""
    ahora = ahora or datetime.now()
    desde = ahora - timedelta(days=dias)
    ultimos: dict[tuple, dict] = {}
    ruta = comun.carpeta_nicho(nicho) / "correcciones.jsonl"
    if not ruta.exists():
        return []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        try:
            c = json.loads(linea)
        except json.JSONDecodeError:
            continue
        if c.get("session_id") and c.get("clip_id"):
            ultimos[(c["session_id"], c["clip_id"])] = c          # la última decisión manda
    salida, cache = [], {}
    for (sesion, clip), c in ultimos.items():
        if c.get("accion") not in ("aprobado", "editado"):
            continue
        try:
            fecha = datetime.fromisoformat(str(c.get("fecha"))[:19])
        except ValueError:
            continue
        if fecha < desde:
            continue
        if sesion not in cache:
            cache[sesion] = entradas_contenido(stream_data / sesion)
        entrada = cache[sesion].get(clip)
        if not entrada:
            continue
        juez = c.get("juez") or {}
        titulo = c.get("titulo_final") or " / ".join(x for x in (juez.get("linea1"), juez.get("linea2")) if x) \
            or " / ".join(x for x in (entrada.get("texto_linea1"), entrada.get("texto_linea2")) if x)
        salida.append({"session_id": sesion, "clip_id": clip, "titulo": titulo, "fecha": fecha.isoformat(),
                       "texto": texto_clip(stream_data / sesion, entrada)})
    return salida


def parecidos(nicho: str, session_dir: Path, stream_data: Path, ahora: datetime | None = None) -> dict[str, list[dict]]:
    """{clip_id de la sesión: [parecidos aprobados]} con similitud ≥ UMBRAL (sin compararse consigo mismo)."""
    entradas = entradas_contenido(session_dir)
    if not entradas:
        return {}
    base = aprobados(nicho, stream_data, ahora)
    if not base:
        return {}
    textos = {f"b{i}": b["texto"] for i, b in enumerate(base)}
    textos.update({f"s:{cid}": texto_clip(session_dir, e) for cid, e in entradas.items()})
    vec = vectores(textos)
    salida: dict[str, list[dict]] = {}
    for cid in entradas:
        propios = []
        for i, b in enumerate(base):
            if b["session_id"] == session_dir.name and b["clip_id"] == cid:
                continue
            sim = coseno(vec[f"s:{cid}"], vec[f"b{i}"])
            if sim >= UMBRAL:
                propios.append({"session_id": b["session_id"], "clip_id": b["clip_id"], "titulo": b["titulo"],
                                "fecha": b["fecha"], "similitud": round(sim, 2)})
        if propios:
            salida[cid] = sorted(propios, key=lambda p: -p["similitud"])[:MAX_PARECIDOS]
    return salida
