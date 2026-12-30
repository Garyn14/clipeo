"""
juez.py — Único filtro de calidad del chunk: decide qué rangos del Agente 2 se publican y
con qué título, contra la MEMORIA DEL NICHO (investigacion/<canal_id>/referencias.yaml:
clips reales medidos en TikTok) y las CORRECCIONES DEL EDITOR (correcciones.jsonl, lo que
se aprobó/editó/descartó en la Revisión).

Flujo por chunk: A1 detecta amplio → A2 ajusta bordes (sin juzgar calidad) → JUEZ decide →
A3 escribe el copy solo de los aprobados → corte. El juez ve todos los candidatos juntos y
decide de forma estructurada: tipo de momento viral, qué está en juego, a qué referencias
reales se parece. Sin memoria para el nicho, el paso se omite y el A3 decide como antes.

Uso interno (pipeline.py, paso "juez"):
    from agentes.juez import run_juez
    resultado = run_juez(rangos, transcripcion=texto, config=config,
                         session_dir=session_dir, chunk_dir=chunk_dir)
"""

import json
import re
from datetime import date, datetime
from pathlib import Path

from agentes.agent3_viral_scorer import _extract_clip, _parse_segments, _timestamp_to_seconds
from agentes import personas as nombres
from ai_client import AIRetryableError, get_client
from core import fuente
from investigacion import comun

MODEL = "claude-sonnet-4-6"

JUEZ_PROMPT = """Eres el JUEZ editorial de una cuenta de clips de un nicho de redes sociales.
Decides qué momentos de un video se publican como clip. Eres el ÚNICO filtro de calidad: los
pasos anteriores buscaron amplio a propósito, así que muchos candidatos no van a servir.
Tu criterio NO es tu opinión general: es la MEMORIA DEL NICHO de abajo, construida con clips
reales medidos en TikTok (outlier = cuántas veces rindió lo normal de su cuenta).

MEMORIA DEL NICHO:
{memoria}
{correcciones}
CÓMO DECIDES (para CADA candidato, en orden):
1. tipo: a cuál de tipos_que_funcionan de la memoria pertenece, o "ninguno".
   Anuncios de tiendas, pitch de productos, precios, aperturas, logística o instrucciones
   internas sin conflicto ni emoción son "ninguno" aunque mencionen cifras, SALVO que la
   descripción de un tipo de la memoria los incluya (p. ej. explicar un producto con algo que
   lo distingue): ahí manda la memoria del nicho. El tipo que sugiere el detector es solo una pista.
2. en_juego: qué está en juego en una frase (dinero de alguien humilde, el orgullo de alguien,
   una relación, un reto…). Si no hay nada en juego, dilo.
3. parecidos: los 2 títulos de la memoria más parecidos a este momento (cópialos tal cual),
   o [] si es "ninguno".
4. publicar: true SOLO si el tipo no es "ninguno", hay algo en juego y el momento se entiende
   solo. No hay tope de clips: publica todos los que cumplan, ninguno si ninguno cumple.
5. fuerza: 1–10 comparando con los outliers de los parecidos (no con tu intuición). Un
   "ninguno" no pasa de 4.
6. titulo: 2 líneas con la formula_titulo, NOMBRANDO al personaje. Va quemado en el video:
   cada línea entre 4 y 7 palabras, con peso parecido (diferencia máxima de 2 palabras); el
   remate o el emoji va en la línea 2. Para saber quién habla usa,
   en este orden: los HABLANTES IDENTIFICADOS, el canal y el título del video (el dueño del
   canal suele ser quien habla y quien regala/vende/reta). Un hablante "posible" es solo una
   pista: si nombra a un personaje distinto del dueño del CANAL, prevalece el dueño del canal
   salvo que la transcripción lo contradiga de forma explícita (ej. alguien lo llama por su
   nombre). Mencionar a otro personaje no lo convierte en quien habla.
   Corrige palabras mal transcritas; nunca copies texto ilegible.

Responde SOLO JSON válido, un objeto por candidato y en el mismo orden:
{{"candidatos": [{{"n": 1, "tipo": "...", "en_juego": "...", "parecidos": ["...", "..."],
  "publicar": true, "fuerza": 8, "linea1": "...", "linea2": "...", "por_que": "una frase"}}]}}"""

_BLOQUE_EJEMPLOS = """
RESULTADOS REALES DE ESTA CUENTA (clips que el editor aprobó y ya se publicaron; x = veces lo normal de la cuenta).
Que el editor aprobara algo parecido NO significa que rindió: si el momento se cuenta como uno que NO RINDIÓ, no lo
publiques aunque el tema sea bueno; si se cuenta como uno que RINDIÓ, sube la fuerza. Compara CÓMO se cuenta, no el tema:
{lineas}
"""

_BLOQUE_CORRECCIONES = """
CORRECCIONES DEL EDITOR (decisiones reales en la revisión; pesan tanto como la memoria —
si el editor descartó o corrigió algo parecido, ajusta tu criterio):
{lineas}
"""


def _leer_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _contexto_video(session_dir: Path, chunk_dir: Path, fuente_sesion: dict | None = None,
                    personas: list | None = None, cliente: str = "") -> str:
    meta = _leer_json(session_dir / "metadata.json")
    lineas = [
        f"VIDEO: «{meta.get('title') or meta.get('fulltitle') or '(sin título)'}»",
        f"CANAL: {meta.get('uploader') or meta.get('channel') or '(desconocido)'}",
    ]
    bloque_fuente = fuente.bloque_juez(fuente_sesion)   # CLIP-27: medios (TV/prensa) y sobre quién trata
    if bloque_fuente:
        lineas.append(bloque_fuente)
    directo = nombres.bloque_contexto(personas or [], session_dir.name, cliente)   # CLIP-166
    if directo:
        lineas.append(directo)
    speakers = _leer_json(chunk_dir / "speaker_map.json")
    identificados = [
        f"  {spk}: {info.get('nombre')} ({info.get('estado')}, {info.get('confianza')})"
        for spk, info in speakers.items()
        if isinstance(info, dict) and info.get("nombre")
    ]
    if identificados:
        lineas.append("HABLANTES IDENTIFICADOS:\n" + "\n".join(identificados))
    return "\n".join(lineas)


def _parsear(raw: str, n_esperados: int) -> list[dict]:
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        data = json.loads(m.group()) if m else None
    except json.JSONDecodeError:
        data = None
    candidatos = (data or {}).get("candidatos")
    if not isinstance(candidatos, list):
        raise AIRetryableError(f"[JUEZ] respuesta sin JSON de candidatos: {raw[:200]}")
    por_n = {c.get("n"): c for c in candidatos if isinstance(c, dict)}
    faltan = [n for n in range(1, n_esperados + 1) if n not in por_n]
    if faltan:
        raise AIRetryableError(f"[JUEZ] faltan veredictos para los candidatos {faltan}")
    return [por_n[n] for n in range(1, n_esperados + 1)]


_BLOQUE_OBJETIVO = """
OBJETIVO DEL CLIENTE (además de la viralidad): VENDER. {venta}
Para CADA candidato da también "comercial": 1-10, cuánto ayuda a vender según lo anterior. Es INDEPENDIENTE de la
memoria y de la fuerza: un momento "ninguno" (pitch, precio, oferta) puede tener comercial alto si se entiende solo.
Una lectura plana de códigos o una instrucción interna no suma. Incluye "comercial" en cada objeto del JSON.
"""


_BLOQUE_MOMENTO = """
TEMAS DEL MOMENTO. Hoy es {hoy}; el video se grabó el {grabado}.
Para CADA candidato da también "del_momento": el tema en 2 a 5 palabras si el clip pierde valor al publicarse dentro de
unas semanas, o null (lo normal). Solo cuenta si es el TEMA del clip, no una mención de paso, y es una de estas dos cosas:
- Un suceso reciente que está en curso: un robo, una pelea, una denuncia, un accidente o una noticia de estos días.
  Una anécdota antigua, una broma, un pique de siempre o una promoción de la tienda NO son sucesos en curso.
- Una fecha que está por llegar (faltan 15 días o menos) o que es hoy. Una fecha que ya pasó es null.
Es solo una etiqueta para el orden de publicación: NO cambia "publicar" ni "fuerza". Ante la duda, null.
Incluye "del_momento" en cada objeto del JSON.
"""

MOMENTO_MAX_DIAS = 7   # CLIP-127: lo que se contó en un video más viejo que esto ya no es del momento


def fecha_grabacion(session_dir: Path) -> date | None:
    """Cuándo se grabó el video: un directo la lleva en el nombre de su carpeta; lo descargado, en metadata.json."""
    m = re.match(r"directo_.*_(\d{8})_\d{6}(?:_c\d+)?$", session_dir.name)
    meta = _leer_json(session_dir / "metadata.json")
    try:
        if m:
            return datetime.strptime(m.group(1), "%Y%m%d").date()
        if meta.get("upload_date"):
            return datetime.strptime(str(meta["upload_date"]), "%Y%m%d").date()
        if meta.get("timestamp"):
            return datetime.fromtimestamp(float(meta["timestamp"])).date()
    except (ValueError, TypeError, OSError, OverflowError):
        pass
    return None


def bloque_momento(grabado: date | None, hoy: date) -> str:
    """CLIP-127: pide marcar los temas del momento, solo si el video es reciente ("" si no se sabe o es viejo)."""
    if grabado is None or (hoy - grabado).days > MOMENTO_MAX_DIAS:
        return ""
    return _BLOQUE_MOMENTO.format(hoy=hoy.isoformat(), grabado=grabado.isoformat())


def _tema(valor) -> str | None:
    """El tema del momento, o None (también si el modelo escribió "null", "no"…)."""
    if not isinstance(valor, str):
        return None
    texto = " ".join(valor.split())[:60]
    return None if texto.lower().strip(".") in ("", "null", "none", "no", "ninguno", "n/a", "-") else texto


def system_prompt(canal_id: str, objetivo: dict | None = None, momento: str = "") -> str | None:
    """Prompt del juez con la memoria, las correcciones, (CLIP-68) el objetivo del cliente y (CLIP-127) el bloque de
    temas del momento; None sin memoria."""
    memoria = comun.cargar_memoria(canal_id)
    if memoria is None:
        return None
    correcciones = comun.cargar_correcciones(canal_id)
    bloque = _BLOQUE_CORRECCIONES.format(lineas=correcciones) if correcciones else ""
    prompt = JUEZ_PROMPT.format(memoria=memoria, correcciones=bloque)
    ejemplos = comun.cargar_ejemplos_propios(canal_id)   # CLIP-159
    if ejemplos:
        prompt += _BLOQUE_EJEMPLOS.format(lineas=ejemplos)
    venta = (objetivo or {}).get("venta")
    if venta:
        prompt += _BLOQUE_OBJETIVO.format(venta=str(venta).strip())
    return prompt + momento


def decidir(fuerza: int, comercial: int | None, publicar_juez: bool, juez_cfg: dict) -> tuple[bool, bool]:
    """(publicar, prioridad). Pura. CLIP-32: con umbral decide la fuerza; CLIP-68: o la nota comercial."""
    umbral = juez_cfg.get("umbral_fuerza")
    umbral_com = juez_cfg.get("umbral_comercial", UMBRAL_COMERCIAL)
    por_viral = fuerza >= umbral if umbral is not None else publicar_juez
    por_venta = comercial is not None and comercial >= umbral_com
    prioridad = fuerza >= FUERZA_PRIORIDAD or (comercial is not None and comercial >= COMERCIAL_PRIORIDAD)
    return por_viral or por_venta, prioridad


FUERZA_PRIORIDAD = 7   # CLIP-32: fuerza >= 7 fue buena 16 de 16 veces en la evaluación del S3
UMBRAL_COMERCIAL = 6   # CLIP-68: por defecto, recomendado por valor comercial desde 6
COMERCIAL_PRIORIDAD = 8


def _fuerza(valor) -> int:
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return 0


def _texto_cerca(segmentos: list, rango: dict, m: int = nombres.MARGEN_S) -> str:
    """Lo que se dice en el clip y un poco antes y después: ahí debe estar la frase que prueba un nombre."""
    ini, fin = (_timestamp_to_seconds(str(rango.get(k) or "0:0")) for k in ("inicio", "fin"))
    tramos = [(ini, fin)] + [tuple(_timestamp_to_seconds(str(s[k])) for k in ("inicio", "fin"))
                             for s in (rango.get("plan_edicion") or {}).get("segmentos") or []]
    return " ".join(re.sub(r"^\[[^\]]*\]\s*(?:SPEAKER_\d+(?:\s*\[[^\]]*\])?:)?", "", linea) for t, linea in segmentos
                    if any(a - m <= t <= b + m for a, b in tramos))


def run_juez(
    rangos: list[dict],
    *,
    transcripcion: str,
    config: dict,
    session_dir: Path,
    chunk_dir: Path,
    fuente_sesion: dict | None = None,
) -> dict:
    """
    Juzga los rangos conservados por el A2 y escribe chunk_dir/juez.json (una decisión por
    candidato, con su rango completo — es lo que consume el A3 en modo copy).
    `fuente_sesion` (CLIP-27): si no se pasa, se lee de pipeline_estado.json de la sesión.
    Devuelve el dict de resultado del paso ({"salidas", "nota"} u {"omitido", "nota"}).
    """
    if fuente_sesion is None:
        fuente_sesion = fuente.leer(session_dir)
    canal_id = (config.get("meta") or {}).get("id", "default")
    objetivo = config.get("objetivo") or {}
    momento = bloque_momento(fecha_grabacion(session_dir), date.today())
    personas = config.get("personas") or []   # CLIP-166
    system = system_prompt(canal_id, objetivo, momento + nombres.bloque_prompt(personas))
    if system is None:
        ruta = comun.ruta_memoria(canal_id).relative_to(comun.RAIZ).as_posix()
        return {"omitido": True, "nota": f"nicho sin memoria ({ruta})"}
    candidatos = [r for r in rangos if r.get("conservar")]
    if not candidatos:
        return {"omitido": True, "nota": "sin candidatos"}

    segmentos = _parse_segments(transcripcion)
    bloques = [_contexto_video(session_dir, chunk_dir, fuente_sesion, personas, canal_id), ""]
    for n, r in enumerate(candidatos, 1):
        inicio, fin = r.get("inicio", "00:00"), r.get("fin", "00:00")
        pico = r.get("pico_original") or {}
        pista = ", ".join(x for x in (
            f"tipo sugerido: {pico['tipo']}" if pico.get("tipo") else "",
            f"en juego: {pico['en_juego']}" if pico.get("en_juego") else "",
        ) if x)
        plan = r.get("plan_edicion")
        if plan:   # dirección editorial (CLIP-31): se juzga el clip dirigido, en orden de montaje
            from agentes.direccion import texto_del_plan
            texto = texto_del_plan(segmentos, plan["segmentos"])
            pista = ", ".join(x for x in (pista, f"clip dirigido: {plan.get('estructura', 'lineal')}, "
                                                 f"{len(plan['segmentos'])} tramo(s)") if x)
        else:
            texto = _extract_clip(segmentos, inicio, fin) or "(sin texto en el rango)"
        bloques.append(
            f"=== CANDIDATO {n} ({inicio} → {fin}, {r.get('duracion_segundos')}s)"
            + (f" — {pista}" if pista else "") + f" ===\n{texto}\n"
        )

    print(f"[JUEZ] {len(candidatos)} candidato(s) contra la memoria de {canal_id}...")
    resp = get_client().messages.create(
        model=MODEL,
        max_tokens=4000,
        system=system,
        messages=[{"role": "user", "content": "\n".join(bloques)}],
    )
    veredictos = _parsear(resp.content[0].text, len(candidatos))

    juez_cfg = config.get("juez") or {}
    de = nombres.duena(personas, session_dir.name)
    if fuente.es_medios(fuente_sesion):   # en medios, la persona de quien trata el video
        de = fuente_sesion.get("sobre") or de
    decisiones = []
    for n, (r, v) in enumerate(zip(candidatos, veredictos), 1):
        publicar_juez = bool(v.get("publicar"))
        fuerza = _fuerza(v.get("fuerza"))
        comercial = _fuerza(v.get("comercial")) if objetivo.get("venta") and v.get("comercial") is not None else None
        publicar, prioridad = decidir(fuerza, comercial, publicar_juez, juez_cfg)
        marca = ("⭐" if prioridad and publicar else "✅") if publicar else "❌"
        com = f" · comercial {comercial}/10" if comercial is not None else ""
        titulo = nombres.comprobar(v, personas, de, _texto_cerca(segmentos, r), _texto_cerca(segmentos, r, 0))
        tema = _tema(v.get("del_momento")) if momento else None
        hoy = f" 🔥 {tema}" if tema else ""
        print(f"  {marca} {v.get('fuerza')}/10{com}{hoy} [{v.get('tipo')}] {titulo['linea1']} — {v.get('por_que', '')}")
        decisiones.append({
            "n": n,
            "inicio": r.get("inicio"),
            "fin": r.get("fin"),
            "publicar": publicar,
            "publicar_juez": publicar_juez,
            "prioridad": prioridad,
            "linea1": titulo["linea1"],
            "linea2": titulo["linea2"],
            "personas": titulo["personas"],
            **{k: v.get(k) for k in ("tipo", "en_juego", "parecidos", "fuerza", "por_que")},
            "comercial": comercial,
            "del_momento": tema,
            "rango": r,
        })

    juez_path = chunk_dir / "juez.json"
    juez_path.write_text(
        json.dumps({"memoria": comun.ruta_memoria(canal_id).relative_to(comun.RAIZ).as_posix(),
                    "decisiones": decisiones}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    n_pub = sum(1 for d in decisiones if d["publicar"])
    return {"salidas": [juez_path], "nota": f"{n_pub}/{len(decisiones)} para publicar"}


def bloque_juez(decision: dict) -> dict:
    """El veredicto resumido que viaja en cada item de contenido.json."""
    return {k: decision.get(k) for k in ("tipo", "en_juego", "parecidos", "fuerza", "comercial", "por_que",
                                         "linea1", "linea2", "del_momento", "personas")}


def nota_clip(decision: dict) -> int:
    """Score del clip para ordenar la revisión: la mayor entre viralidad y valor comercial (CLIP-68)."""
    return max(_fuerza(decision.get("fuerza")), _fuerza(decision.get("comercial")))
