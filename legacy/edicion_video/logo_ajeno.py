"""
logo_ajeno.py — CLIP-145: difumina el logo de otra app (PRISM Live, Kick) que viene quemado en la grabación.

TikTok no recomienda videos con la marca de agua o el logo de otro (diagnóstico CLIP-126). El logo está quieto durante
todo el directo, así que se busca en la imagen que queda al quitar lo que se mueve (la mediana de varios cuadros):

  buscar(video)                  → qué logo hay y dónde; una vez por video, guardado en logo_ajeno.json de la sesión
  presente(video, logo, tramos)  → ¿se ve en este clip? Un directo puede tenerlo solo en una parte
  filtro(logo, ancho, alto)      → rellena la caja con lo que la rodea y la difumina con borde suave (puro)
  plan(video, tramos, ...)       → (filtro o None, aviso para la revisión o None)

El filtro va primero, sobre la fuente: por eso sirve igual con encuadre, pantalla partida, foto abajo o video completo.
Si hay duda no toca el clip: avisa. `EDICION_LOGO_AJENO=no` (interruptor del panel) lo apaga.

Logo nuevo: su recorte en gris, tal como se ve con el lado corto del video en 1080 px, en assets/logos/<nombre>.png,
y una entrada en LOGOS.
"""

from __future__ import annotations

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CARPETA = Path(__file__).parent / "assets" / "logos"
LOGOS = {"prism": "PRISM Live", "kick_fritzsport": "Kick", "kick_francovidal": "Kick"}   # archivo → nombre para el operador

VERSION = 1               # súbela si cambian las plantillas o los umbrales: invalida lo guardado
LADO = 1080               # las plantillas están medidas con el lado corto del video en este tamaño
ESCALAS = (1.0, 0.9, 1.1, 0.8, 1.25)
TRAMOS, CUADROS = 3, 8    # tres medianas de ocho cuadros: un logo que solo está en una parte también aparece
SEGURO, DUDA = 0.70, 0.55
VISIBLE = 0.45            # en el clip ya se sabe dónde mirar: basta menos parecido que para buscarlo
MARGEN = 0.012            # aire alrededor del logo (fracción del lado corto)
BORDE = 0.022             # ancho del borde suave
SIGMA = 10 / 1080


def activado(nicho: str | None = None) -> bool:
    from edicion_video.marca import _SI, ajuste_de
    return ajuste_de(nicho, "EDICION_LOGO_AJENO", "si") in _SI


# ── Imagen ──────────────────────────────────────────────────

def _medidas(ancho: int, alto: int) -> tuple[int, int]:
    e = LADO / min(ancho, alto)
    return round(ancho * e / 2) * 2, round(alto * e / 2) * 2


def _cuadro(video_path, t: float, medidas: tuple[int, int], previo: str = ""):
    import numpy as np
    w, h = medidas
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-ss", f"{t:.2f}", "-i", str(video_path),
                        "-frames:v", "1", "-vf", f"{previo + ',' if previo else ''}scale={w}:{h},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    return np.frombuffer(r.stdout, np.uint8).reshape(h, w) if len(r.stdout) == w * h else None


def _quieto(video_path, tiempos: list[float], medidas: tuple[int, int], previo: str = ""):
    """Mediana de los cuadros: lo que se mueve se borra y lo quieto (el logo) queda. None si no se pudo leer."""
    import numpy as np
    with ThreadPoolExecutor(3) as ex:
        cuadros = [c for c in ex.map(lambda t: _cuadro(video_path, t, medidas, previo), tiempos) if c is not None]
    return np.median(cuadros, axis=0).astype(np.uint8) if cuadros else None


def _plantilla(nombre: str, escala: float):
    import cv2
    import numpy as np
    # no cv2.imread: en Windows falla si la ruta tiene tildes
    img = cv2.imdecode(np.fromfile(str(CARPETA / f"{nombre}.png"), np.uint8), cv2.IMREAD_GRAYSCALE)
    if escala == 1:
        return img
    return cv2.resize(img, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA)


def comparar(imagen, nombre: str, escala: float = 1.0) -> tuple[float, int, int, int, int]:
    """(parecido 0–1, x, y, ancho, alto) del mejor lugar de `imagen` para ese logo."""
    import cv2
    p = _plantilla(nombre, escala)
    h, w = p.shape
    if imagen.shape[0] < h or imagen.shape[1] < w:
        return 0.0, 0, 0, w, h
    _, valor, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(imagen, p, cv2.TM_CCOEFF_NORMED))
    return (float(valor) if abs(valor) <= 1.001 else 0.0), x, y, w, h   # una zona lisa puede dar infinito


def localizar(imagen) -> dict:
    """El logo conocido que más se parece a algo de la imagen: {logo, parecido, escala, caja en fracciones}.
    Primero a mitad de tamaño (varias veces más rápido) y luego se afina alrededor de lo encontrado."""
    import cv2
    alto, ancho = imagen.shape
    mitad = cv2.resize(imagen, (ancho // 2, alto // 2), interpolation=cv2.INTER_AREA)
    mejor = {"parecido": -1.0}
    for nombre in LOGOS:
        _, escala, x, y = max((v, e, x, y) for e in ESCALAS for v, x, y, *_ in [comparar(mitad, nombre, e / 2)])
        h, w = _plantilla(nombre, escala).shape
        x0, y0 = max(0, 2 * x - 8), max(0, 2 * y - 8)
        v, dx, dy, w, h = comparar(imagen[y0:y0 + h + 16, x0:x0 + w + 16], nombre, escala)
        x, y = x0 + dx, y0 + dy
        if v > mejor["parecido"]:
            mejor = {"logo": nombre, "parecido": round(v, 3), "escala": escala,
                     "caja": [round(x / ancho, 5), round(y / alto, 5), round(w / ancho, 5), round(h / alto, 5)]}
    return mejor


# ── Búsqueda ────────────────────────────────────────────────

def _leer(ruta: Path, video: str, huella: list) -> dict | None:
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))[video]
        return d if d["huella"] == huella else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _guardar(ruta: Path, video: str, dato: dict) -> None:
    try:
        todo = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
    except (OSError, ValueError):
        todo = {}
    todo = dict(todo if isinstance(todo, dict) else {}, **{video: dato})
    tmp = ruta.with_name(f"{ruta.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(todo, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(ruta)
    except OSError as e:   # sin poder guardar solo se pierde tiempo: se vuelve a buscar en el siguiente clip
        print(f"         Logo    : no se pudo guardar lo encontrado ({type(e).__name__})")
        tmp.unlink(missing_ok=True)


def buscar(video_path, duracion_s: float, ancho: int, alto: int, carpeta: Path | None = None) -> dict | None:
    """{logo, parecido, escala, caja} del logo ajeno del video, o None si no hay nada que se le parezca (< DUDA)."""
    ruta, video = Path(carpeta or Path(video_path).parent) / "logo_ajeno.json", Path(video_path).name
    st = Path(video_path).stat()
    huella = [VERSION, st.st_size, int(st.st_mtime)]      # si el directo sigue grabando, se vuelve a buscar
    dato = _leer(ruta, video, huella)
    if dato is None:
        n, medidas, mejor = TRAMOS * CUADROS, _medidas(ancho, alto), None
        for k in range(TRAMOS):
            tiempos = [duracion_s * (i + 0.5) / n for i in range(k * CUADROS, (k + 1) * CUADROS)]
            imagen = _quieto(video_path, tiempos, medidas)
            if imagen is None:
                continue
            r = localizar(imagen)
            if mejor is None or r["parecido"] > mejor["parecido"]:
                mejor = r
            if mejor["parecido"] >= 0.9:
                break
        if not mejor:
            raise RuntimeError("no se pudo leer ningún cuadro")
        dato = {"huella": huella, "encontrado": mejor}
        _guardar(ruta, video, dato)
    r = dato["encontrado"]
    return r if r["parecido"] >= DUDA else None


def presente(video_path, logo: dict, tramos: list[tuple[float, float]], ancho: int, alto: int,
             previo: str = "", cuadros: int = 6) -> float:
    """Parecido (0–1) con el logo, en su sitio y durante estos tramos. `previo`: filtro que se aplica antes de mirar."""
    medidas = _medidas(ancho, alto)
    x, y, w, h = (round(v * m) for v, m in zip(logo["caja"], (*medidas, *medidas)))
    a, mejor = 12, 0.0
    for t0, t1 in tramos:
        tiempos = [t0 + (t1 - t0) * (i + 0.5) / cuadros for i in range(cuadros)]
        imagen = _quieto(video_path, tiempos, medidas, previo)
        if imagen is None:
            raise RuntimeError("no se pudo leer el tramo del clip")
        zona = imagen[max(0, y - a):y + h + a, max(0, x - a):x + w + a]
        mejor = max(mejor, comparar(zona, logo["logo"], logo["escala"])[0])
    return mejor


# ── Filtro (puro) ───────────────────────────────────────────

def filtro(logo: dict, ancho: int, alto: int) -> str:
    """Cadena sin etiqueta de entrada ni de salida, sobre la fuente en su tamaño original."""
    lado = min(ancho, alto)
    aire = MARGEN * lado
    x, y, w, h = (v * m for v, m in zip(logo["caja"], (ancho, alto, ancho, alto)))

    def par(v: float) -> int:      # yuv420 pide medidas pares
        return int(v) // 2 * 2

    # delogo necesita al menos un píxel de imagen a cada lado de la caja
    x0, y0 = max(2, par(x - aire)), max(2, par(y - aire))
    x1, y1 = min(par(ancho) - 2, par(x + w + aire) + 2), min(par(alto) - 2, par(y + h + aire) + 2)
    b = max(4, par(BORDE * lado))
    X0, Y0, X1, Y1 = max(0, x0 - b), max(0, y0 - b), min(par(ancho), x1 + b), min(par(alto), y1 + b)
    W, H = X1 - X0, Y1 - Y0

    def rampa(eje: str, antes: int, despues: int, largo: int) -> str:
        """1 sobre el logo; baja a 0 en el margen que haya a cada lado."""
        return f"min(1\\,min(({eje}+1)/{antes}\\,({largo}-{eje})/{despues}))"
    mascara = f"255*{rampa('X', x0 - X0, X1 - x1, W)}*{rampa('Y', y0 - Y0, Y1 - y1, H)}"
    return (f"split=2[_la][_lb];color=c=black:s={W}x{H}:r=1:d=1,format=gray,geq=lum='{mascara}'[_lm];"
            f"[_lb]delogo=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0},crop={W}:{H}:{X0}:{Y0},"
            f"gblur=sigma={SIGMA * lado:.1f},format=yuva420p[_lc];[_lc][_lm]alphamerge[_ld];"
            f"[_la][_ld]overlay={X0}:{Y0},format=yuv420p")


# ── Decisión ────────────────────────────────────────────────

def plan(video_path, tramos: list[tuple[float, float]], duracion_s: float | None, ancho: int,
         alto: int, carpeta: Path | None = None, nicho: str | None = None) -> tuple[str | None, str | None]:
    """(filtro que va antes de todo o None, aviso para la revisión o None). Nunca cuesta un clip."""
    tramos = [t for t in tramos if t[1] > t[0]]
    if not (activado(nicho) and tramos and duracion_s and ancho and alto):
        return None, None
    try:
        import cv2  # noqa: F401
    except ImportError:
        return None, None
    try:
        logo = buscar(video_path, duracion_s, ancho, alto, carpeta)
        visto = presente(video_path, logo, tramos, ancho, alto) if logo else 0.0
        if visto < VISIBLE:
            return None, None
        nombre = LOGOS[logo["logo"]]
        if logo["parecido"] < SEGURO:
            print(f"         Logo    : quizá de {nombre} (parecido {logo['parecido']:.2f}) → no se toca")
            return None, f"puede tener el logo de {nombre}; por la duda no se difuminó: míralo antes de aprobar"
        f = filtro(logo, ancho, alto)
        queda = presente(video_path, logo, tramos, ancho, alto, previo=f)
        print(f"         Logo    : {nombre} difuminado (parecido {visto:.2f} → {queda:.2f})")
        if queda >= VISIBLE:
            return f, f"el logo de {nombre} se difuminó, pero todavía podría notarse: míralo antes de aprobar"
        return f, None
    except Exception as e:  # noqa: BLE001 — buscar el logo nunca cuesta un clip
        print(f"  ⚠️  Logo ajeno: {type(e).__name__}: {e}")
        return None, "no se pudo comprobar si tiene el logo de otra app"
