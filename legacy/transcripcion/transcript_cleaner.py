"""
transcript_cleaner.py — Corrige errores de transcripción de nombres conocidos.

Usa los personajes definidos en el config del ecosistema para detectar y
corregir variantes erróneas que Whisper genera (confusión S/C, vocales
dobles, vocales extras al final).
"""

import re
import unicodedata
from collections import Counter

_VOWELS = set("aeiouáéíóú")


def _first_letter_swap(name: str) -> str | None:
    if not name:
        return None
    first = name[0].upper()
    if first == "S":
        return "C" + name[1:]
    if first == "C":
        return "S" + name[1:]
    return None


def _generate_variants(canonical: str) -> set[str]:
    result: set[str] = set()

    def _add_with_swap(s: str) -> None:
        result.add(s)
        sw = _first_letter_swap(s)
        if sw:
            result.add(sw)

    # 1. Primera letra S↔C
    sw = _first_letter_swap(canonical)
    if sw:
        result.add(sw)

    # 2. Agregar/quitar vocal al final
    if canonical[-1].lower() in _VOWELS:
        trimmed = canonical[:-1]
        _add_with_swap(trimmed)
    else:
        for v in ("a", "e", "o"):
            _add_with_swap(canonical + v)

    # 3. Doblar cada vocal en su propia posición (ej: Sideral → Siideral)
    for i, ch in enumerate(canonical):
        if ch.lower() in _VOWELS:
            doubled = canonical[:i] + ch + canonical[i:]
            _add_with_swap(doubled)

    # 4. Re-insertar cada vocal antes de vocales posteriores
    #    (cubre Sideral → Sidereal: la 'e' de pos 3 insertada antes de la 'a' en pos 5)
    vowel_positions = [i for i, c in enumerate(canonical) if c.lower() in _VOWELS]
    for k, i in enumerate(vowel_positions):
        ch = canonical[i]
        for j in vowel_positions[k + 1:]:
            inserted = canonical[:j] + ch + canonical[j:]
            _add_with_swap(inserted)

    result.discard(canonical)
    return result


def clean_known_names(text: str, config: dict, silent: bool = False) -> str:
    """
    Reemplaza variantes erróneas de nombres conocidos por su forma canónica.

    El nombre canónico es el primero en la lista "nombres" de cada personaje.
    Si config no tiene "personajes", retorna el texto sin cambios.
    """
    personajes = config.get("personajes")
    if not personajes:
        return text

    resultado = text
    total_corrections = 0

    for personaje in personajes:
        nombres = personaje.get("nombres", [])
        if not nombres:
            continue
        canonical = nombres[0]
        variants = _generate_variants(canonical)

        # Correcciones explícitas: nombres multi-palabra del config
        # (evita falsos positivos de nombres de una sola palabra)
        for nombre_extra in nombres[1:]:
            if " " in nombre_extra:
                variants.add(nombre_extra)

        # Mayor longitud primero para evitar reemplazos parciales
        for variant in sorted(variants, key=len, reverse=True):
            pattern = r"\b" + re.escape(variant) + r"\b"
            count = len(re.findall(pattern, resultado, flags=re.IGNORECASE))
            if count > 0:
                resultado = re.sub(pattern, canonical, resultado, flags=re.IGNORECASE)
                print(f'[CLEANER] "{variant}" → "{canonical}" ({count} ocurrencias)')
                total_corrections += count

    if total_corrections > 0:
        print("[CLEANER] Transcripción limpiada ✅")
    elif not silent:
        print("[CLEANER] Sin correcciones necesarias")

    return resultado


# ── CLIP-163: nombres que el transcriptor escribe de oído ("jorjito", "matiwazi", "tío Yolo") ──────

_LARGO_MIN = 6   # por debajo, un cambio de una letra ya es otra palabra


def _sonido(palabra: str) -> str:
    """Cómo suena una palabra en español latino, para comparar escrituras distintas de un mismo nombre."""
    w = unicodedata.normalize("NFD", palabra.lower()).encode("ascii", "ignore").decode()
    w = re.sub(r"[^a-z]", "", w)
    w = re.sub(r"g(?=[ei])", "j", w)
    w = re.sub(r"c(?=[ei])", "s", w)
    for a, b in (("ch", "x"), ("gua", "wa"), ("hua", "wa"), ("gu", "g"), ("qu", "k"), ("ll", "y"), ("h", ""),
                 ("v", "b"), ("z", "s"), ("c", "k")):
        w = w.replace(a, b)
    return re.sub(r"(.)\1", r"\1", w)


def _a_una_letra(a: str, b: str) -> bool:
    """¿a y b son iguales o se diferencian en una sola letra (cambiada, de más o de menos)?"""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:]
    corto, largo = sorted((a, b), key=len)
    return corto[i:] == largo[i + 1:]


def corregir_nombres(segmentos: list, nombres: list | None) -> tuple[list, dict]:
    """
    Corrige en el texto y en las palabras de cada segmento los nombres de `nombres` (clave `nombres_transcripcion` del
    nicho). Cada uno: {nombre, oidos?: [...], tras?: [...]}.
      - Nombre largo (6 letras o más): se corrige lo que suena igual o a una letra de distancia.
      - `oidos`: escrituras exactas a corregir; con `tras`, solo si la palabra anterior es una de esas.
    Devuelve (segmentos nuevos, {"jorjito → Jorgito": veces}).
    """
    if not nombres:
        return segmentos, {}
    reglas = [(n["nombre"], _sonido(n["nombre"]) if len(n["nombre"]) >= _LARGO_MIN else None,
               {o.lower() for o in n.get("oidos", [])}, {t.lower() for t in n.get("tras", [])}) for n in nombres]
    propios = {n["nombre"].lower() for n in nombres}
    cuenta: Counter = Counter()

    def corregir(texto: str, previa: str, contar: bool) -> tuple[str, str]:
        def cambio(m: re.Match) -> str:
            nonlocal previa
            token, antes = m.group(0), previa
            previa = token.lower()
            if previa in propios:
                return token
            for nombre, sonido, oidos, tras in reglas:
                if (previa in oidos and (not tras or antes in tras)) or (
                        sonido and len(token) >= _LARGO_MIN and _a_una_letra(_sonido(token), sonido)):
                    if contar:
                        cuenta[f"{token} → {nombre}"] += 1
                    previa = nombre.lower()
                    return nombre
            return token
        return re.sub(r"[^\W\d_]+", cambio, texto), previa

    salida, prev_texto, prev_palabra = [], "", ""
    for seg in segmentos:
        nuevo = dict(seg)
        nuevo["text"], prev_texto = corregir(seg.get("text", ""), prev_texto, True)
        palabras = []
        for w in seg.get("words", []):
            escrita, prev_palabra = corregir(w.get("word", ""), prev_palabra, False)
            palabras.append({**w, "word": escrita})
        nuevo["words"] = palabras
        salida.append(nuevo)
    return salida, dict(cuenta)
