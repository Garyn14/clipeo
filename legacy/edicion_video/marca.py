"""
marca.py — herramientas de marca del clip (V3: CLIP-137, 139 y 142).

Decide qué herramientas lleva un clip y las dibuja como imágenes que FFmpeg superpone en la misma pasada del corte:
  - título de marca   Anton en dos niveles, color de la cuenta y emojis a color (`drawtext` no los dibuja)
  - marca de agua     el sello (logo) de la cuenta, chico, en la esquina inferior derecha
  - placa final       el último cuadro difuminado con el sello de la cuenta

Una herramienta se usa solo si pasa tres filtros, en este orden:
  1. el nicho tiene una marca activa (config/marcas.yaml)
  2. la herramienta está prendida (Ajustes del cliente o, si no fija nada, Configuración general; se relee en cada clip)
  3. el clip la admite (p. ej. sin título si el clip va "sin texto"; sin placa si pasaría de 90 s)
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

ANCHO, ALTO = 1080, 1920
ANCHO_TEXTO = 900                # los directos (1:2) ocupan 960 px con bordes negros: el texto queda dentro del video
BLANCO = (255, 255, 255)
PLACA_S = 2.5
DURACION_MAX_S = 90.0            # Facebook Reels por API: hasta 90 s
TITULO_Y = 230                   # alto del título en video vertical
AGUA_ANCHO, AGUA_DERECHA, AGUA_BASE, AGUA_OPACIDAD = 216, 1000, 1850, 0.92
CTA_Y = 1580                     # con sello, el llamado final sube para no quedar debajo de él

_FUENTES = Path(__file__).parent / "assets" / "fonts"
_ANTON = _FUENTES / "Anton-Regular.ttf"
_EMOJI = _FUENTES / "NotoColorEmoji-noflags.ttf"
_EMOJI_PX = 109                  # único tamaño que trae la fuente: se dibuja así y se reescala
_CONFIG = Path(__file__).parent.parent / "config" / "marcas.yaml"

_ENVS = (Path(__file__).parent.parent / ".env", Path(__file__).parent.parent.parent / ".env")

_SI = ("1", "si", "sí", "true")
_PLACA_OPCIONES = ("no", "mitad", "todos")


# ── Qué lleva el clip ─────────────────────────────────────────

def _del_env(clave: str) -> str:
    """El valor escrito en el .env (legacy/.env gana sobre el de la raíz), o ""."""
    from dotenv import dotenv_values
    for ruta in _ENVS:
        try:
            valor = (dotenv_values(ruta).get(clave) or "").strip() if ruta.exists() else ""
        except (OSError, ValueError):
            valor = ""
        if valor:
            return valor.lower()
    return ""


def _ajuste(clave: str, defecto: str) -> str:
    """Interruptor general del panel, releído en cada clip: el del .env y, sin valor ahí, el entorno."""
    return _del_env(clave) or (os.environ.get(clave) or "").strip().lower() or defecto


def clave_cliente(clave: str, nicho: str) -> str:
    """CLIP-149: nombre en el .env del valor propio de un cliente (EDICION_LOGO_AJENO__tio_yolu)."""
    return f"{clave}__{nicho}"


def ajuste_de(nicho: str | None, clave: str, defecto: str) -> str:
    """CLIP-149: el valor propio del cliente o, si no tiene, el general. El propio se lee solo del archivo: al quitarlo
    en el panel deja de valer en el siguiente clip, aunque la corrida lo haya cargado en su entorno al arrancar."""
    return (_del_env(clave_cliente(clave, nicho)) if nicho else "") or _ajuste(clave, defecto)


def marca_del_nicho(nicho: str | None, ruta: Path | None = None) -> dict | None:
    """La marca activa del nicho, o None. Una configuración ilegible o incompleta no frena el corte: se avisa y sigue."""
    if not nicho:
        return None
    try:
        import yaml
        datos = yaml.safe_load((ruta or _CONFIG).read_text(encoding="utf-8")) or {}
        fila = (datos.get("nichos") or {}).get(nicho)
        if not fila or fila.get("activa") is not True:
            return None
        m = datos["marcas"][fila["marca"]]
        color = str(m["color"])
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(f"color inválido {color!r}")
        return {"id": fila["marca"], "nombre": str(m["nombre"]), "sello": str(m["sello"]), "distintivo": str(m["distintivo"]),
                "color": tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))}
    except Exception as e:  # noqa: BLE001
        print(f"         ⚠ Marca   : config/marcas.yaml no se pudo usar ({type(e).__name__}: {e}) → corte sin marca")
        return None


def plan_para(nicho: str | None, clave: str) -> dict | None:
    """Herramientas que corresponden a este clip: {marca, titulo, marca_agua, placa}; None si ninguna.
    `clave` identifica al clip y reparte la placa de forma estable cuando va en la mitad."""
    marca = marca_del_nicho(nicho)
    if not marca:
        return None
    placa = ajuste_de(nicho, "EDICION_PLACA_FINAL", "no")
    if placa not in _PLACA_OPCIONES:
        placa = "no"
    plan = {
        "marca": marca,
        "titulo": ajuste_de(nicho, "EDICION_TITULO_MARCA", "si") in _SI,
        "marca_agua": ajuste_de(nicho, "EDICION_MARCA_AGUA", "si") in _SI,
        "placa": placa == "todos" or (placa == "mitad" and _mitad(clave)),
    }
    return plan if plan["titulo"] or plan["marca_agua"] or plan["placa"] else None


def _mitad(clave: str) -> bool:
    return int(hashlib.md5(f"placa:{clave}".encode("utf-8")).hexdigest(), 16) % 2 == 0


def placa_cabe(duracion_total: float) -> bool:
    return duracion_total + PLACA_S <= DURACION_MAX_S


# ── Texto ─────────────────────────────────────────────────────

def _es_emoji(ch: str) -> bool:
    o = ord(ch)
    return 0x1F300 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF or o in (0x2B50, 0x2B55)


def limpiar(texto: str) -> str:
    """Deja letras que Anton tiene y emojis simples. De un emoji compuesto (unido con ZWJ) queda solo el primero; se
    quitan tonos de piel, banderas y selectores, que sin motor de composición saldrían como cuadros."""
    t = re.sub(r"\u200d.", "", (texto or "").replace("\ufe0f", ""))
    t = re.sub("[\U0001F3FB-\U0001F3FF]", "", t)
    t = t.replace("«", "“").replace("»", "”")   # en Anton « » parecen << >>
    t = "".join(c for c in t if _es_emoji(c) or (ord(c) < 0x0250 and c.isprintable()) or c in "“”‘’–—…")
    return re.sub(r"\s+", " ", t).strip().upper()


def _tramos(texto: str) -> list[tuple[bool, str]]:
    salida: list[list] = []
    for ch in texto:
        e = _es_emoji(ch)
        if salida and salida[-1][0] == e and not e:
            salida[-1][1] += ch
        else:
            salida.append([e, ch])
    return [(e, t) for e, t in salida]


def _anton(px: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(_ANTON), px)


def _emoji(ch: str, px: int):
    """El emoji como imagen de `px` de alto, o None si la fuente no lo tiene."""
    from PIL import Image, ImageDraw, ImageFont
    fuente = ImageFont.truetype(str(_EMOJI), _EMOJI_PX)
    lienzo = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(lienzo).text((8, 8), ch, font=fuente, embedded_color=True)
    caja = lienzo.getbbox()
    if not caja:
        return None
    img = lienzo.crop(caja)
    return img.resize((max(1, round(img.width * px / img.height)), px), Image.LANCZOS)


def _ancho(texto: str, px: int) -> float:
    fuente = _anton(px)
    return sum(px * 1.02 if e else fuente.getlength(t) for e, t in _tramos(texto))


def _partir(texto: str) -> list[str]:
    """Parte el texto en dos líneas lo más parejas posible."""
    palabras = texto.split(" ")
    if len(palabras) < 2:
        return [texto]
    cortes = [(" ".join(palabras[:i]), " ".join(palabras[i:])) for i in range(1, len(palabras))]
    return list(min(cortes, key=lambda c: abs(_ancho(c[0], 50) - _ancho(c[1], 50))))


def ajustar(texto: str, px: int, minimo: int, ancho_max: int = ANCHO_TEXTO) -> tuple[list[str], int]:
    """(líneas, tamaño) para que el texto entre en `ancho_max`: primero se achica y, si baja de `minimo`, se parte en dos."""
    def achicar(lineas: list[str], tope: int) -> int:
        p = px
        while p > tope and max(_ancho(x, p) for x in lineas) > ancho_max:
            p -= 2
        return p
    p = achicar([texto], minimo)
    if _ancho(texto, p) <= ancho_max:
        return [texto], p
    lineas = _partir(texto)
    return lineas, achicar(lineas, 24)


def _alto_linea(px: int) -> int:
    return round(px * 1.22)


def _linea(img, texto: str, px: int, color, y: int, borde: int) -> None:
    from PIL import ImageDraw
    d, fuente = ImageDraw.Draw(img), _anton(px)
    x = (ANCHO - _ancho(texto, px)) / 2
    for e, t in _tramos(texto):
        if e:
            dibujo = _emoji(t, round(px * 0.95))
            if dibujo:
                img.alpha_composite(dibujo, (max(0, round(x)), round(y + px * 0.34)))
            x += px * 1.02
        else:
            d.text((x + 4, y + 6), t, font=fuente, fill=(0, 0, 0, 160))
            d.text((x, y), t, font=fuente, fill=color, stroke_width=borde, stroke_fill=(0, 0, 0))
            x += fuente.getlength(t)


def _lienzo():
    from PIL import Image
    return Image.new("RGBA", (ANCHO, ALTO), (0, 0, 0, 0))


# ── Las imágenes ──────────────────────────────────────────────

def titulo(linea1: str, linea2: str, color, barra: int = 0, apertura: bool = False, centro: int | None = None):
    """Línea 1 chica y blanca, línea 2 grande en el color de la cuenta (con una sola línea, va la grande). En apertura
    va más grande y hacia el centro. Con franja arriba del video (`barra`), el título se acomoda dentro de ella.
    `centro` (CLIP-138): alto donde centrar el bloque (la costura de la pantalla partida).
    Devuelve la imagen, o None si no queda texto."""
    l1, l2 = limpiar(linea1), limpiar(linea2)
    if not l2:
        l1, l2 = "", l1
    if not l2:
        return None
    px1, px2, borde1, borde2 = (76, 150, 7, 11) if apertura else (62, 112, 6, 9)
    bloques = []
    if l1:
        lineas, px = ajustar(l1, px1, 40)
        bloques += [(x, px, BLANCO, borde1) for x in lineas]
    lineas, px = ajustar(l2, px2, 72)
    bloques += [(x, px, color, borde2) for x in lineas]
    alto = sum(_alto_linea(b[1]) for b in bloques)
    if centro is not None:
        y = centro - alto // 2
    elif apertura:
        y = 640
    elif barra:
        y = max(50, barra - alto - 15)
    else:
        y = TITULO_Y
    img = _lienzo()
    for texto, px, tono, borde in bloques:
        _linea(img, texto, px, tono, y, borde)
        y += _alto_linea(px)
    return img


def sello(marca: dict, ancho: int):
    """El logo de la cuenta: NANDO en blanco y el distintivo en su color, inclinado como un sticker. Se dibuja al doble
    y se reduce, para que el giro no deje bordes dentados."""
    from PIL import Image, ImageDraw, ImageFilter
    e = 2 * ancho / 340
    img = Image.new("RGBA", (round(360 * e), round(290 * e)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def caja(x, y, w, h, fondo, texto, tinta, margen):
        d.rounded_rectangle([round(v * e) for v in (x, y, x + w, y + h)], radius=round(8 * e), fill=fondo)
        fuente = _anton(round(100 * e))
        rec = fuente.getbbox(texto)
        letra = Image.new("RGBA", (rec[2] - rec[0], rec[3] - rec[1]), (0, 0, 0, 0))
        ImageDraw.Draw(letra).text((-rec[0], -rec[1]), texto, font=fuente, fill=tinta)
        tam = (round((w - 2 * margen) * e), round((h - 26) * e))
        img.alpha_composite(letra.resize(tam, Image.LANCZOS), (round((x + margen) * e), round((y + 13) * e)))

    r, g, b = marca["color"]
    tinta = (17, 17, 17) if 0.299 * r + 0.587 * g + 0.114 * b > 150 else BLANCO
    caja(42, 34, 276, 110, BLANCO, marca["sello"], (17, 17, 17), 20)
    caja(18, 140, 324, 124, marca["color"], marca["distintivo"], tinta, 20)
    img = img.rotate(7, Image.BICUBIC, expand=True)
    sombra = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sombra.putalpha(img.getchannel("A").point(lambda a: round(a * 0.6)).filter(ImageFilter.GaussianBlur(5 * e)))
    sombra.alpha_composite(img)
    sombra = sombra.crop(img.getbbox())
    return sombra.resize((ancho, round(sombra.height * ancho / sombra.width)), Image.LANCZOS)


def marca_agua(marca: dict):
    """El sello en la esquina inferior derecha (posición elegida por el operador el 2026-12-19)."""
    img, logo = _lienzo(), sello(marca, AGUA_ANCHO)
    logo.putalpha(logo.getchannel("A").point(lambda a: round(a * AGUA_OPACIDAD)))
    img.alpha_composite(logo, (AGUA_DERECHA - logo.width, AGUA_BASE - logo.height))
    return img


def placa(marca: dict):
    img, logo = _lienzo(), sello(marca, 760)
    img.alpha_composite(logo, ((ANCHO - logo.width) // 2, 600))
    _linea(img, "SÍGUENOS PARA MÁS", 84, BLANCO, 600 + logo.height + 40, 7)
    return img


# ── El tramo de FFmpeg ────────────────────────────────────────

def tramo(filtro: str, plan: dict, linea1: str, linea2: str, modo_titulo: str | None, duracion: float,
          carpeta: Path, indice: int, barra: int = 0, apertura_s: float = 4.0,
          partida: str | None = None) -> tuple[str, list[Path], list[str]]:
    """Agrega a `filtro` (1080×1920, sin etiqueta de salida) las herramientas del plan.
    modo_titulo: "fijo" (todo el clip) | "fijo_inicial" (apertura) | None (sin título de marca).
    partida (CLIP-138): expresión de FFmpeg verdadera en los tramos con pantalla partida; ahí el título va en la
    costura entre los dos paneles y, en el resto, en su lugar de siempre.
    indice: primer número de entrada libre. Devuelve (filtro, imágenes a pasar como entradas, herramientas aplicadas)."""
    entradas: list[Path] = []
    aplicadas: list[str] = []
    partes = [filtro]

    def superponer(img, nombre: str, cuando: str | None) -> None:
        ruta = Path(carpeta) / f"{nombre}.png"
        img.save(ruta)
        n = indice + len(entradas)
        entradas.append(ruta)
        partes[-1] += f"[_mk{n}]"
        partes.append(f"[_mk{n}][{n}:v]overlay=0:0" + (f":enable='{cuando}'" if cuando else ""))

    if plan["placa"]:
        partes[-1] += f",trim=duration={duracion:.3f},setpts=PTS-STARTPTS"
    if plan["titulo"] and modo_titulo:
        apertura = modo_titulo == "fijo_inicial"
        img = titulo(linea1, linea2, plan["marca"]["color"], barra, apertura)
        if img is not None:
            inicio = f"lt(t,{apertura_s:.1f})" if apertura else None
            if partida:
                from edicion_video.partida import COSTURA_Y
                costura = titulo(linea1, linea2, plan["marca"]["color"], centro=COSTURA_Y)
                superponer(img, "titulo", "*".join(x for x in (inicio, f"not({partida})") if x))
                superponer(costura, "titulo_costura", "*".join(x for x in (inicio, f"({partida})") if x))
            else:
                superponer(img, "titulo", inicio)
            aplicadas.append("titulo_apertura" if apertura else "titulo")
    if plan["marca_agua"]:
        superponer(marca_agua(plan["marca"]), "agua", None)
        aplicadas.append("marca_agua")
    if plan["placa"]:
        desde = f"gte(t,{duracion:.3f})"
        partes[-1] += (f",tpad=stop_mode=clone:stop_duration={PLACA_S},boxblur=20:2:enable='{desde}',"
                       f"eq=brightness=-0.25:enable='{desde}'")
        superponer(placa(plan["marca"]), "placa", desde)
        aplicadas.append("placa")
    return ";".join(partes), entradas, aplicadas
