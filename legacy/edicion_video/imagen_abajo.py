"""
imagen_abajo.py — CLIP-144: el video arriba y, abajo, una foto de lo que se nombra (el producto).

Paso 1: la foto la elige el operador en Revisión → Editar. Es un cuadro del MISMO video, recortado; no se usan imágenes
de internet. Cada clip guarda sus fotos en su entrada de contenido.json:

  "imagenes": [{"t": 2219.4, "recorte": {"x": 0.41, "y": 0.18, "ancho": 0.3}, "desde": 2217.0, "hasta": 2225.0}]

  t              segundo del video de la sesión de donde sale la foto
  recorte        esquina y ancho, como fracción del cuadro (el alto sale de la proporción del panel)
  desde, hasta   cuándo se ve, también en segundos del video; los dos en null = todo el clip

Los tiempos son del video y no del clip: si el operador mueve el inicio del clip, la foto sigue entrando con la frase.

  validar(...)    → lista limpia, o ImagenInvalidaError      (puro)
  ventanas(...)   → [(foto, desde, hasta)] dentro del corte  (puro)
  filtro(...)     → filtro de FFmpeg 1080×1920               (puro)
  preparar(...)   → extrae las fotos y junta todo
`EDICION_IMAGEN_ABAJO=no` (interruptor del panel) la apaga.
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

from edicion_video.partida import FRANJA, PANEL_ALTO, PROPORCION   # la misma geometría de la pantalla partida

MAX_FOTOS = 4
MIN_ANCHO = 0.08          # recortes más angostos que esto salen borrosos al ampliar
MIN_VENTANA_S = 0.5       # lo que quede a la vista menos que esto es un parpadeo: no se pone
ACERCAMIENTO = 0.10       # la foto crece 10% mientras está en pantalla
ALTO_PANEL_VIDEO = 0.9    # parte del alto de la fuente que muestra el panel de arriba
Y_FOTO = PANEL_ALTO + FRANJA


class ImagenInvalidaError(ValueError):
    pass


def activado(nicho: str | None = None) -> bool:
    from edicion_video.marca import _SI, ajuste_de
    return ajuste_de(nicho, "EDICION_IMAGEN_ABAJO", "si") in _SI


# ── Datos (puro) ────────────────────────────────────────────

def _numero(valor, nombre: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ImagenInvalidaError(f"foto: {nombre} no es un número")
    return float(valor)


def validar(imagenes: list[dict] | None, duracion_video: float | None = None) -> list[dict]:
    if not imagenes:
        return []
    if len(imagenes) > MAX_FOTOS:
        raise ImagenInvalidaError(f"como mucho {MAX_FOTOS} fotos por clip")
    salida = []
    for img in imagenes:
        t = _numero(img.get("t"), "el momento")
        if t < 0 or (duracion_video and t > duracion_video):
            raise ImagenInvalidaError("foto: el momento elegido está fuera del video")
        r = img.get("recorte") or {}
        x, y, ancho = (_numero(r.get(k), f"el recorte ({k})") for k in ("x", "y", "ancho"))
        if not (0 <= x < 1 and 0 <= y < 1 and MIN_ANCHO <= ancho <= 1):
            raise ImagenInvalidaError("foto: el recorte se sale del cuadro o es demasiado chico")
        desde, hasta = img.get("desde"), img.get("hasta")
        if (desde is None) != (hasta is None):
            raise ImagenInvalidaError("foto: falta el segundo en que entra o en que sale")
        if desde is not None:
            desde, hasta = _numero(desde, "la entrada"), _numero(hasta, "la salida")
            if hasta - desde < MIN_VENTANA_S:
                raise ImagenInvalidaError("foto: tiene que salir después de entrar")
        salida.append({"t": round(t, 3), "recorte": {"x": round(x, 4), "y": round(y, 4), "ancho": round(ancho, 4)},
                       "desde": desde, "hasta": hasta})
    return salida


def ventanas(imagenes: list[dict], inicio_s: float, duracion_s: float) -> list[tuple[dict, float, float]]:
    """Qué foto se ve y entre qué segundos del corte. Las de momento van después: quedan encima de una fija."""
    salida = []
    for img in sorted(imagenes, key=lambda i: i.get("desde") is not None):
        if img.get("desde") is None:
            a, b = 0.0, float(duracion_s)
        else:
            a, b = max(0.0, img["desde"] - inicio_s), min(float(duracion_s), img["hasta"] - inicio_s)
        if b - a >= MIN_VENTANA_S:
            salida.append((img, round(a, 3), round(b, 3)))
    return salida


def caja(recorte: dict, ancho: int, alto: int) -> tuple[int, int, int, int]:
    """(x, y, w, h) en píxeles, con la proporción del panel y siempre dentro del cuadro."""
    w = min(recorte["ancho"] * ancho, ancho, alto * PROPORCION)
    w, h = int(w) // 2 * 2, int(w / PROPORCION) // 2 * 2
    return int(min(max(recorte["x"] * ancho, 0), ancho - w)), int(min(max(recorte["y"] * alto, 0), alto - h)), w, h


def cuando(vs: list[tuple[dict, float, float]]) -> str:
    """Expresión de FFmpeg verdadera mientras hay una foto (para el título en la costura)."""
    return "+".join(f"between(t,{a:.3f},{b - 0.001:.3f})" for _, a, b in vs) or "0"


def panel_video(alto: int) -> tuple[int, int]:
    """(ancho, alto) en píxeles de la fuente de lo que muestra el panel de arriba."""
    h = int(alto * ALTO_PANEL_VIDEO) // 2 * 2
    return int(h * PROPORCION) // 2 * 2, h


def filtro(vs: list[tuple[dict, float, float]], camara: list[tuple[float, int]], completo: str, alto: int) -> str:
    """Cadena sin etiqueta de entrada ni de salida (como la del encuadre). `completo`: lo que se ve sin foto.
    `camara`: [(t, x)] del panel de arriba. Las fotos son las entradas 1, 2… de FFmpeg."""
    from edicion_video.encuadre import expresion_x
    w, h = panel_video(alto)
    partes = [f"split=2[_ia][_ib];[_ia]{completo}[_ic];"
              f"[_ib]crop=w={w}:h={h}:x='{expresion_x(camara)}':y=0,scale=1080:{PANEL_ALTO},setsar=1,"
              f"pad=1080:1920:0:0:black[_iv0]"]
    for i, (_, a, b) in enumerate(vs):
        z = f"(1+{ACERCAMIENTO}*min(max(t-{a:.3f}\\,0)/{b - a:.3f}\\,1))"
        partes.append(
            f"[{i + 1}:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB+{a:.3f}/TB,trim=end={b:.3f},"
            f"scale=w='2*trunc(540*{z})':h='2*trunc({PANEL_ALTO // 2}*{z})':eval=frame:flags=bicubic,"
            f"crop=1080:{PANEL_ALTO},setsar=1[_if{i}]")
        partes.append(f"[_iv{i}][_if{i}]overlay=0:{Y_FOTO}:eof_action=pass:"
                      f"enable='between(t,{a:.3f},{b - 0.001:.3f})'[_iv{i + 1}]")
    partes.append(f"[_ic][_iv{len(vs)}]overlay=0:0:enable='{cuando(vs)}'")
    return ";".join(partes)


# ── Video ───────────────────────────────────────────────────

def extraer(video_path, t: float, destino: Path, recorte: tuple[int, int, int, int] | None = None,
            ancho: int | None = None, previo: str = "") -> Path:
    """Guarda el cuadro del segundo `t` (recortado al panel, o entero y reducido). RuntimeError si no se pudo.
    `previo`: filtro sobre el cuadro completo, antes de recortar (el logo difuminado, CLIP-145)."""
    vf = []
    if recorte:
        x, y, w, h = recorte
        vf = [*([previo] if previo else []), f"crop={w}:{h}:{x}:{y}", f"scale=1080:{PANEL_ALTO}:flags=lanczos", "setsar=1"]
    elif ancho:
        vf = [f"scale='min({ancho},iw)':-2"]
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video_path), "-frames:v", "1",
                        *(["-vf", ",".join(vf)] if vf else []), "-q:v", "3", str(destino)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode != 0 or not Path(destino).exists():
        raise RuntimeError(f"no se pudo sacar el cuadro del segundo {t:.1f}")
    return Path(destino)


def nitido_cerca(video_path, t: float, recorte: tuple[int, int, int, int], margen: float = 1.0,
                 paso: float = 0.1) -> float:
    """El segundo (a ±margen) donde lo que está dentro del recorte sale más nítido. Sin OpenCV, el mismo `t`."""
    try:
        import cv2
    except ImportError:
        return t
    x, y, w, h = recorte
    cap = cv2.VideoCapture(str(video_path))
    try:
        mejor, mejor_t, ultimo = -1.0, t, None
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t - margen) * 1000)
        while True:
            ahora = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            ok, cuadro = cap.read()
            if not ok or ahora > t + margen:
                return round(mejor_t, 3)
            if ultimo is not None and ahora - ultimo < paso:
                continue
            ultimo = ahora
            gris = cv2.cvtColor(cuadro[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
            valor = float(cv2.Laplacian(gris, cv2.CV_64F).var())
            if valor > mejor:
                mejor, mejor_t = valor, ahora
    finally:
        cap.release()


def _camara(video_path, inicio_s: float, duracion_s: float, ancho: int, alto: int,
            persona: str | None) -> list[tuple[float, int]]:
    """[(t, x)] del panel de arriba: sigue a la cara como el encuadre; sin caras claras, el centro."""
    from edicion_video import encuadre
    from edicion_video.partida import recorte_fijo
    w, _ = panel_video(alto)
    centro = [(0.0, max(0, (ancho - w) // 2))]
    try:
        muestras = encuadre.detectar_caras(video_path, inicio_s, duracion_s, encuadre.cargar_referencias(persona))
        muestras = [(t, [c for c in caras if c[1] + c[3] / 2 < alto]) for t, caras in muestras]
        plan = encuadre.planificar(muestras, ancho, alto) or recorte_fijo(muestras, ancho, alto)
    except Exception as e:   # noqa: BLE001 — sin detector la foto igual sirve, con el video centrado
        print(f"         Foto    : sin seguimiento de cara ({type(e).__name__}) → video centrado")
        return centro
    if not plan:
        return centro
    medio = encuadre.ancho_recorte(alto) / 2
    return [(t, int(min(max(x + medio - w / 2, 0), ancho - w))) for t, x in plan]


def preparar(video_path, imagenes: list[dict], inicio_s: float, duracion_s: float, ancho: int, alto: int,
             completo, carpeta: Path, franja_inferior: float = 0.0,
             persona: str | None = None, previo: str = "") -> tuple[str, str, list[Path]] | None:
    """(filtro, expresión de cuándo hay foto, archivos de las fotos) o None si ninguna cae en este corte.
    `completo`: función que devuelve el filtro de lo que se ve sin foto; no se llama si la foto va todo el clip."""
    from edicion_video.encuadre import alto_util
    vs = ventanas(imagenes, inicio_s, duracion_s)
    if not vs:
        return None
    util = alto_util(alto, franja_inferior)
    if ancho < panel_video(util)[0]:
        raise ImagenInvalidaError("el video no es horizontal")
    archivos = [extraer(video_path, img["t"], Path(carpeta) / f"foto_{i}.png", caja(img["recorte"], ancho, alto),
                        previo=previo)
                for i, (img, _, _) in enumerate(vs)]
    fija = any(a <= 0 and b >= duracion_s for _, a, b in vs)
    base = "scale=1080:1920,setsar=1" if fija else completo()
    f = filtro(vs, _camara(video_path, inicio_s, duracion_s, ancho, util, persona), base, util)
    print("         Foto    : " + ", ".join(f"{a:.1f}–{b:.1f} s" for _, a, b in vs))
    return f, cuando(vs), archivos
