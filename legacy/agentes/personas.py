"""
personas.py — CLIP-166: nombrar a alguien en un título solo cuando hay prueba de que es esa persona.

El nicho declara a sus personas en `personas:` (contexto/nichos/<id>.yaml): cómo se les llama y qué cuentas son suyas.
El juez entrega, por cada persona que nombra, la frase del video que lo prueba y su papel ("su trabajador", "una
clienta"). Aquí se comprueba sin IA:

- la dueña de la cuenta del directo no necesita prueba (es quien habla en su propio live);
- las demás, solo si la frase existe cerca del clip y ahí se dice su nombre o su trato ("tío", "jefa");
- si se deduce por el contexto ("mi hijo") y la frase existe, el nombre se queda y la revisión muestra en qué se basó;
- si su nombre se dice dentro del clip pero no hay frase que lo pruebe, se queda y la revisión lo avisa;
- sin prueba, en el título va su papel en vez del nombre, y la revisión avisa con qué nombre venía.

Un nicho sin `personas:` funciona como antes.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

MARGEN_S = 30   # la frase que prueba el nombre puede estar un poco antes o después del clip


def _plano(texto: str) -> str:
    t = unicodedata.normalize("NFD", str(texto or "").lower()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", t))


def _formas(persona: dict) -> list[str]:
    todas = [persona.get("nombre")] + list(persona.get("formas") or [])
    return sorted({_plano(f) for f in todas if _plano(f)}, key=len, reverse=True)


def cuenta_de_directo(session_id: str) -> str | None:
    """directo_<cliente>_<cuenta>_<fecha>_<hora>[_c00N] → "<cliente>_<cuenta>" (los dos pueden llevar "_")."""
    m = re.match(r"directo_(.+)_\d{8}_\d{6}(?:_c\d+)?$", session_id)
    return m.group(1) if m else None


def _es_su_cuenta(persona: dict, cuenta: str) -> bool:
    return any(cuenta.lower().endswith("_" + str(c).lower().lstrip("@")) for c in persona.get("cuentas") or [])


def duena(personas: list[dict], session_id: str) -> str | None:
    """De quién es el video: en un directo, la dueña de la cuenta (None si no está declarada); en el resto, el
    personaje principal del nicho."""
    cuenta = cuenta_de_directo(session_id)
    if cuenta:
        return next((p["nombre"] for p in personas if _es_su_cuenta(p, cuenta)), None)
    return next((p["nombre"] for p in personas if p.get("principal")), None)


def bloque_contexto(personas: list[dict], session_id: str, cliente: str = "") -> str:
    """Lo que el juez debe saber de la cuenta del directo ("" si el video no es un directo)."""
    cuenta = cuenta_de_directo(session_id)
    if not personas or not cuenta:
        return ""
    usuario = cuenta[len(cliente) + 1:] if cliente and cuenta.startswith(cliente + "_") else cuenta
    de = duena(personas, session_id)
    quien = (f"es de {de}: suele ser quien habla" if de else
             "en ella hablan distintas personas: dedúcelo de lo que se dice, no de la cuenta")
    return f"DIRECTO en la cuenta @{usuario}: {quien}."


_BLOQUE = """
NOMBRES CON PRUEBA. Personas conocidas: {nombres}.
Un nombre equivocado arruina el clip. En los directos la transcripción NO dice quién habla: que se mencione a alguien no
significa que sea quien habla ni a quien le hablan. Trabaja en dos pasos:
1. linea1/linea2: tu mejor título, NOMBRANDO a quien creas que es, como siempre. No quites nombres por falta de prueba.
2. Agrega a cada objeto del JSON:
- "personas": una entrada por cada persona conocida nombrada en linea1/linea2:
  {{"nombre": "...", "prueba": "...", "contexto": "...", "rol": "..."}}.
  "prueba" es la frase EXACTA de la transcripción (dentro del clip o justo al lado) que muestra que es esa persona: le
  hablan por su nombre o como se le dice ({tratos}), se presenta o la presentan. Sin una frase así, "prueba" va vacía;
  no la inventes ni la completes.
  "contexto" (solo si "prueba" va vacía): la frase EXACTA que, sin decir su nombre, deja claro que solo puede ser esa
  persona por su parentesco o su papel único (p. ej. la madre de Matiwasi que dice "mi hijo" delante de él es la Tía
  Yolu). Si podría ser otra persona (un trabajador, un cliente, un camarógrafo cualquiera) o tienes dudas, va vacía.
  "rol" (siempre): 1 a 3 palabras que puedan ir en el título en lugar del nombre, con su artículo o posesivo y sin
  nombres propios: "su trabajador", "su vendedora", "una clienta", "el jefe", "la jefa", "su hijo".
La falta de prueba NO cambia "publicar" ni baja la "fuerza": de eso se encarga otro paso.
"""


def bloque_prompt(personas: list[dict]) -> str:
    if not personas:
        return ""
    tratos = "; ".join(f'{p["nombre"]}: ' + ", ".join(f'"{t}"' for t in p["tratos"]) for p in personas if p.get("tratos"))
    return _BLOQUE.format(nombres=", ".join(p["nombre"] for p in personas), tratos=tratos or "un apodo suyo")


def nombradas(titulo: str, personas: list[dict]) -> list[dict]:
    """Personas del nicho que aparecen en el título. "Tía Yolu" no cuenta como "Tío Yolu": gana la forma más larga."""
    plano = f" {_plano(titulo)} "
    pares = sorted(((f, i) for i, p in enumerate(personas) for f in _formas(p)), key=lambda x: -len(x[0]))
    vistos: set[int] = set()
    for forma, i in pares:
        if f" {forma} " in plano:
            vistos.add(i)
            plano = plano.replace(f" {forma} ", " | ")
    return [personas[i] for i in sorted(vistos)]


def _citada(frase: str, texto_cerca: str) -> bool:
    """La frase (de 2 palabras o más) está de verdad en lo que se dice cerca del clip."""
    f = _plano(re.sub(r"\[[^\]]*\]", " ", frase))
    return " " in f and f" {f} " in f" {_plano(texto_cerca)} "


def _hay_prueba(persona: dict, frase: str, texto_cerca: str, personas: list[dict]) -> bool:
    f = _plano(re.sub(r"\[[^\]]*\]", " ", frase))
    if not f or f" {f} " not in f" {_plano(texto_cerca)} ":
        return False
    if persona in nombradas(frase, personas):
        return True
    # "tío" a secas vale para el Tío Yolu, salvo que la frase nombre a otra persona ("tía Yolu", "tío Fritz" no lo prueban)
    return not nombradas(frase, personas) and any(
        re.search(rf"\b{t}\b(?!\s+[A-ZÁÉÍÓÚÑ])", frase) or
        re.search(rf"\b{t.capitalize()}\b(?!\s+[A-ZÁÉÍÓÚÑ])", frase) for t in persona.get("tratos") or [])


def comprobar(veredicto: dict, personas: list[dict], de: str | None, texto_cerca: str,
              texto_clip: str = "") -> dict:
    """{linea1, linea2, personas}: el título que se usa y en qué se apoya cada nombre."""
    l1, l2 = veredicto.get("linea1") or "", veredicto.get("linea2") or ""
    citadas = {_plano(p.get("nombre")): str(p.get("prueba") or "")
               for p in veredicto.get("personas") or [] if isinstance(p, dict)}
    roles = {_plano(p.get("nombre")): str(p.get("rol") or "").strip()
             for p in veredicto.get("personas") or [] if isinstance(p, dict)}
    contextos = {_plano(p.get("nombre")): str(p.get("contexto") or "").strip()
                 for p in veredicto.get("personas") or [] if isinstance(p, dict)}
    detalle, sin_prueba = [], []
    for p in nombradas(f"{l1} {l2}", personas):
        frase = citadas.get(_plano(p["nombre"]), "")
        deducida = contextos.get(_plano(p["nombre"]), "")
        if not _hay_prueba(p, frase, texto_cerca, personas) and _hay_prueba(p, deducida, texto_cerca, personas):
            frase = deducida   # la puso como contexto, pero ahí se dice su nombre
        if p["nombre"] == de:
            detalle.append({"nombre": p["nombre"], "confirmado": True, "prueba": "es su cuenta"})
        elif _hay_prueba(p, frase, texto_cerca, personas):
            detalle.append({"nombre": p["nombre"], "confirmado": True, "prueba": f"«{frase.strip()}»"})
        elif _citada(deducida, texto_cerca):   # deducida: queda con aviso
            detalle.append({"nombre": p["nombre"], "confirmado": False,
                            "prueba": f"por el contexto: «{deducida}»"})
        elif p in nombradas(texto_clip, personas):   # lo nombran en el clip, sin saber si es quien sale: queda con aviso
            detalle.append({"nombre": p["nombre"], "confirmado": False, "prueba": "se dice en el clip"})
        else:
            detalle.append({"nombre": p["nombre"], "confirmado": False, "prueba": ""})
            sin_prueba.append(p)
    if not sin_prueba:
        return {"linea1": l1, "linea2": l2, "personas": {"detalle": detalle} if detalle else None}
    nuevo = f"{l1}\n{l2}"
    for p in sin_prueba:   # se cambia solo el nombre dudoso; el resto del título queda igual
        rol = roles.get(_plano(p["nombre"]), "")
        if not rol or len(rol.split()) > 4 or nombradas(rol, personas):
            rol = p.get("papel") or ""   # el juez no dio uno que sirva: el del nicho
        if not rol:
            return {"linea1": l1, "linea2": l2, "personas": {"detalle": detalle}}
        nuevo = _sustituir(nuevo, p, rol, personas)
    n1, n2 = nuevo.split("\n", 1)
    return {"linea1": n1, "linea2": n2,
            "personas": {"detalle": detalle, "titulo_con_nombre": " / ".join(x for x in (l1, l2) if x)}}


def sin_nombrar(info: dict | None) -> list[str]:
    """Los nombres que se quitaron del título por falta de prueba: tampoco van en la descripción."""
    if not (info or {}).get("titulo_con_nombre"):
        return []
    return [d["nombre"] for d in info["detalle"] if not d["confirmado"] and not d["prueba"]]


# ── Corregir el nombre una sola vez ──────────────────────────────────────────────────────────────

def _reemplazo(antes: str, despues: str, persona: dict) -> str | None:
    """Qué puso el operador en el lugar del nombre ("Jorgito" → "su trabajador"); None si reescribió el título."""
    a, b = antes.split(), despues.split()
    pa, pb = [_plano(x) for x in a], [_plano(x) for x in b]
    for forma in _formas(persona):
        n = forma.split()
        for i in range(len(pa) - len(n) + 1):
            if pa[i:i + len(n)] != n:
                continue
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, pa, pb, autojunk=False).get_opcodes():
                # el cambio cubre el nombre y, como mucho, el artículo de al lado
                if op == "replace" and i1 <= i and i2 >= i + len(n) and (i2 - i1) <= len(n) + 1 and j2 - j1 <= 4:
                    nuevo = " ".join(b[j1:j2]).strip(".,;:!¡?¿«»\"/")
                    nuevo = re.sub(r"^(?:al|del)\s+", "el ", nuevo, flags=re.IGNORECASE)
                    return re.sub(r"^(?:a|de)\s+", "", nuevo, flags=re.IGNORECASE)
    return None


_LETRAS = {"a": "[aáAÁ]", "e": "[eéEÉ]", "i": "[iíIÍ]", "o": "[oóOÓ]", "u": "[uúüUÚ]", "n": "[nñNÑ]"}


def _con_preposicion(prep: str, nuevo: str) -> str:
    """"a"/"de" + lo nuevo, con su contracción: a + el vendedor → al vendedor; del + su trabajador → de su trabajador."""
    base = {"al": "a", "del": "de"}.get(prep.lower(), prep.lower())
    if prep[:1].isupper():
        base = base.capitalize()
    primera, _, resto = nuevo.partition(" ")
    if primera.lower() == "el":
        return f"{base}l {resto}"
    return f"{base}l {nuevo}" if prep.lower() in ("al", "del") and _plano(primera) == "tio" else f"{base} {nuevo}"


def _patron(forma: str) -> str:
    return r"\s+".join("".join(_LETRAS.get(c, f"[{c}{c.upper()}]") for c in w) for w in forma.split())


def _sustituir(texto: str, persona: dict, nuevo: str, personas: list[dict]) -> str:
    """Cambia el nombre de `persona` por `nuevo`. Se buscan a la vez los nombres de todos, del más largo al más corto:
    "Tía Yolu" se reconoce entera y no se le cambia el "Yolu" que comparte con el Tío Yolu."""
    formas = sorted(((f, p["nombre"]) for p in personas for f in _formas(p)), key=lambda x: -len(x[0]))
    grupos = "|".join(f"(?P<f{n}>{_patron(f)})" for n, (f, _) in enumerate(formas))

    def poner(m: re.Match) -> str:
        cual = next(n for n in range(len(formas)) if m.group(f"f{n}") is not None)
        if formas[cual][1] != persona["nombre"]:
            return m.group(0)
        antes = m.string[:m.start()].rstrip()
        texto_nuevo = _con_preposicion(m.group("prep"), nuevo) if m.group("prep") else nuevo
        empieza = not antes or antes[-1] in ".!?¡¿"
        return texto_nuevo[:1].upper() + texto_nuevo[1:] if empieza else texto_nuevo
    return re.sub(rf"(?<![\w#@])(?:(?P<prep>[Aa]l?|[Dd]el?)\s+)?(?:(?:[Ee]l|[Ll]a)\s+)?(?:{grupos})(?!\w)", poner, texto)


def _sin_sus_etiquetas(lista: list, persona: dict) -> list:
    pegadas = {f.replace(" ", "") for f in _formas(persona)}
    return [h for h in lista if _plano(h).replace(" ", "") not in pegadas]


def corregir_textos(clip: dict, antes: str, despues: str, personas: list[dict]) -> list[str]:
    """El operador quitó un nombre del título: se quita también de descripciones, título de YouTube y etiquetas del
    clip (lo modifica). Devuelve los nombres que siguen en las descripciones porque no se supo con qué cambiarlos."""
    quedan = {p["nombre"] for p in nombradas(despues, personas)}
    pendientes = []
    for persona in nombradas(antes, personas):
        if persona["nombre"] in quedan:
            continue
        nuevo = _reemplazo(antes, despues, persona)
        clip["hashtags"] = _sin_sus_etiquetas(clip.get("hashtags") or [], persona)
        sigue = False
        for pub in (clip.get("publicacion") or {}).values():
            if not isinstance(pub, dict):
                continue
            for campo in ("hashtags", "tags_backend"):
                if pub.get(campo):
                    pub[campo] = _sin_sus_etiquetas(pub[campo], persona)
            for campo in ("descripcion", "titulo_alt"):
                if pub.get(campo) and nuevo:
                    pub[campo] = _sustituir(pub[campo], persona, nuevo, personas)
                sigue = sigue or persona in nombradas(pub.get(campo) or "", personas)
        if sigue:
            pendientes.append(persona["nombre"])
    return pendientes
