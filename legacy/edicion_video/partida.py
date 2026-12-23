"""
partida.py — CLIP-138: pantalla partida (arriba/abajo) para fuentes horizontales.

Aprobada por el operador el 2026-12-21 tras el contraste con un podcast 16:9 (stream_data/_v3_partida_podcast).
Con fuente vertical o grabada con el celular no suma (contraste del 2026-12-18): solo entra con video horizontal.

El clip se parte en tramos (los bordes caen en los cambios de toma) y cada tramo va de una de tres formas:
  dos      plano abierto con dos personas: la del centro arriba, la otra abajo (la reacción)
  archivo  montaje con recuadros (plantilla del canal, config/pantalla_partida.yaml): conductores arriba,
           el material de archivo abajo
  una      primer plano o sin caras claras: el encuadre de siempre (CLIP-38)
Si los tramos partidos no llegan a MIN_PARTIDA del clip, no se parte nada: sigue el encuadre de siempre.

  etiquetar(...)  → etiqueta por muestra                (puro)
  tramos(...)     → [(t0, t1, etiqueta)]                 (puro)
  planear(...)    → [Tramo] con los recuadros de cada uno (puro)
  filtro(...)     → filtro de FFmpeg 1080×1920           (puro)
  partir(...)     → junta todo y nunca lanza: ante cualquier problema devuelve None.
`EDICION_PANTALLA_PARTIDA=no` (interruptor del panel) la apaga.
"""

from __future__ import annotations

import re
import statistics as st
import subprocess
from dataclasses import dataclass
from pathlib import Path

PANEL_ALTO = 956                 # cada mitad: 1080×956; entre ambas, una franja negra de 8 px
FRANJA = 8
PROPORCION = 1080 / PANEL_ALTO   # ancho/alto de cada recorte
COSTURA_Y = PANEL_ALTO + FRANJA // 2   # alto de la línea entre paneles (el título va centrado ahí)
MIN_PARTIDA = 0.3                # parte partida mínima del clip para usarla
MIN_TRAMO_S = 1.0                # tramos más cortos se pegan al anterior (un parpadeo del detector no es una toma)
AJUSTE_CORTE_S = 1.2             # los bordes se mueven al cambio de toma más cercano dentro de este margen
SEPARACION = 0.18                # dos personas: centros separados al menos esta fracción del ancho
ZONA_ALTA = 0.22                 # caras con el centro más arriba que esto no cuentan (afiches y fotos en la pared)
MIN_CARA = 0.04                  # caras más chicas que esta fracción del alto no cuentan (gente al fondo)
MAX_GRUPOS = 3                   # geometrías distintas de paneles por clip (cada una es una rama del filtro)
CONFIG = Path(__file__).resolve().parent.parent / "config" / "pantalla_partida.yaml"


@dataclass
class Tramo:
    t0: float
    t1: float
    tipo: str                        # "dos" | "archivo" | "una"
    arriba: tuple | None = None      # (x, y, w, h) en píxeles de la fuente
    abajo: tuple | None = None


def activado(nicho: str | None = None) -> bool:
    from edicion_video.marca import _SI, ajuste_de
    return ajuste_de(nicho, "EDICION_PANTALLA_PARTIDA", "si") in _SI


# ── Plantillas de montaje por canal ─────────────────────────

def plantilla_del_canal(canal: str | None, ruta: Path | None = None) -> dict | None:
    """La plantilla de montaje cuyo `canales` coincide con el canal de la fuente (sin mayúsculas ni espacios)."""
    if not canal:
        return None
    import yaml
    try:
        datos = yaml.safe_load((ruta or CONFIG).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    clave = re.sub(r"\W", "", canal.lower())
    for nombre, p in (datos.get("plantillas") or {}).items():
        if any(re.sub(r"\W", "", str(c).lower()) in clave for c in p.get("canales") or []):
            return dict(p, nombre=nombre)
    return None


def detectar_recuadros(video_path, inicio_s: float, duracion_s: float, plantilla: dict, paso: float = 0.5,
                       ancho_det: int = 480) -> list[tuple | None]:
    """Por muestra, el rectángulo (en píxeles de la fuente) que ocupan los recuadros del montaje, o None."""
    import cv2
    import numpy as np
    from edicion_video.agent4_video_cutter import _detect_video_info
    info = _detect_video_info(Path(video_path))
    ancho, alto = info.get("width") or 0, info.get("height") or 0
    if not ancho or not alto:
        return []
    h_det = round(alto * ancho_det / ancho / 2) * 2
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{inicio_s:.3f}", "-t", f"{duracion_s:.3f}", "-i", str(video_path),
         "-vf", f"fps={1 / paso:g},scale={ancho_det}:{h_det}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        capture_output=True, timeout=300)
    bajo, alto_hsv = (tuple(v) for v in plantilla["color_hsv"])
    tam, k = ancho_det * h_det * 3, ancho / ancho_det
    salida = []
    for i in range(len(proc.stdout) // tam):
        cuadro = np.frombuffer(proc.stdout[i * tam:(i + 1) * tam], np.uint8).reshape(h_det, ancho_det, 3)
        mascara = cv2.inRange(cv2.cvtColor(cuadro, cv2.COLOR_BGR2HSV), bajo, alto_hsv)
        mascara[int(h_det * (1 - plantilla.get("ignorar_abajo", 0.0))):, :] = 0
        contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cajas = [cv2.boundingRect(c) for c in contornos]
        cajas = [c for c in cajas if c[2] > plantilla.get("min_ancho", 0.3) * ancho_det
                 and c[3] > plantilla.get("min_alto", 0.35) * h_det]
        if cajas:
            x, y, w, h = max(cajas, key=lambda c: c[2] * c[3])
            salida.append(tuple(round(v * k) for v in (x, y, w, h)))
        else:
            salida.append(None)
    return salida


# ── Plan (puro) ─────────────────────────────────────────────

def _validas(caras: list[tuple], alto: int) -> list[tuple]:
    return [c for c in caras if c[1] + c[3] / 2 > ZONA_ALTA * alto and c[3] >= MIN_CARA * alto]


def _es_dos(caras: list[tuple], ancho: int) -> bool:
    if len(caras) < 2:
        return False
    xs = sorted(c[0] + c[2] / 2 for c in caras)
    grande = max(c[2] for c in caras)
    # todas parecidas de tamaño: un primer plano con alguien chiquito al fondo no es un plano de dos
    return xs[-1] - xs[0] >= SEPARACION * ancho and min(c[2] for c in caras) >= 0.45 * grande


def etiquetar(muestras: list[tuple[float, list[tuple]]], recuadros: list[tuple | None] | None,
              ancho: int, alto: int) -> list[str]:
    recuadros = recuadros or []
    salida = []
    for i, (_, caras) in enumerate(muestras):
        if i < len(recuadros) and recuadros[i]:
            salida.append("archivo")
        else:
            salida.append("dos" if _es_dos(_validas(caras, alto), ancho) else "una")
    return salida


def tramos(tiempos: list[float], etiquetas: list[str], duracion: float, cortes: list[float] | None = None,
           paso: float = 0.5) -> list[list]:
    """Agrupa muestras seguidas con la misma etiqueta en tramos [t0, t1, etiqueta] que cubren [0, duracion]."""
    if not etiquetas:
        return []
    seg: list[list] = []
    for t, e in zip(tiempos, etiquetas):
        if seg and seg[-1][2] == e:
            seg[-1][1] = t + paso
        else:
            seg.append([t, t + paso, e])
    limpio: list[list] = []
    for s in seg:
        if limpio and (s[1] - s[0] < MIN_TRAMO_S or limpio[-1][2] == s[2]):
            limpio[-1][1] = s[1]
        else:
            limpio.append(s)
    if len(limpio) > 1 and limpio[0][1] - limpio[0][0] < MIN_TRAMO_S:
        limpio[1][0] = limpio[0][0]
        limpio.pop(0)
    for a, b in zip(limpio, limpio[1:]):
        cerca = [c for c in cortes or [] if abs(c - b[0]) <= AJUSTE_CORTE_S and a[0] < c < b[1]]
        if cerca:
            a[1] = b[0] = round(min(cerca, key=lambda c: abs(c - b[0])), 3)
    limpio[0][0], limpio[-1][1] = 0.0, round(duracion, 3)
    return limpio


def _caja(cx: float, cy: float, w: float, ancho: int, alto: int) -> tuple:
    w = min(w, ancho, alto * PROPORCION)
    h = w / PROPORCION
    w, h = int(w) // 2 * 2, int(h) // 2 * 2
    x = int(min(max(cx - w / 2, 0), ancho - w))
    y = int(min(max(cy - h / 2, 0), alto - h))
    return x, y, w, h


def _panel_cara(c: list[float], ancho: int, alto: int) -> tuple:
    """Recorte alrededor de una persona: unas 3 caras de ancho, la cara en el tercio alto."""
    w = min(max(3.0 * c[2], 0.22 * ancho), 0.47 * ancho)
    return _caja(c[0] + c[2] / 2, c[1] + c[3] / 2 + 0.12 * w / PROPORCION, w, ancho, alto)


def _asientos(caras: list[tuple], ancho: int, n_muestras: int) -> list[list[float]]:
    """Agrupa las caras del tramo por posición horizontal; cada grupo estable es una persona sentada."""
    if not caras:
        return []
    orden = sorted(caras, key=lambda c: c[0] + c[2] / 2)
    grupos, actual = [], [orden[0]]
    for c in orden[1:]:
        if (c[0] + c[2] / 2) - (actual[-1][0] + actual[-1][2] / 2) > 0.08 * ancho:
            grupos.append(actual)
            actual = []
        actual.append(c)
    grupos.append(actual)
    minimo = max(1, n_muestras // 3)
    return [[st.median(c[i] for c in g) for i in range(4)] for g in grupos if len(g) >= minimo]


def planear(muestras: list[tuple[float, list[tuple]]], recuadros: list[tuple | None] | None, plantilla: dict | None,
            ancho: int, alto: int, duracion: float, cortes: list[float] | None = None,
            paso: float = 0.5) -> list[Tramo] | None:
    """Los tramos del clip con sus recuadros, o None si la pantalla partida no conviene."""
    if not muestras or ancho <= alto:
        return None
    etiquetas = etiquetar(muestras, recuadros if plantilla else None, ancho, alto)
    plan: list[Tramo] = []
    for t0, t1, e in tramos([t for t, _ in muestras], etiquetas, duracion, cortes, paso):
        idx = [i for i, (t, _) in enumerate(muestras) if t0 <= t < t1] or [0]
        tramo = Tramo(t0, t1, "una")
        if e == "archivo":
            cajas = [recuadros[i] for i in idx if i < len(recuadros) and recuadros[i]]
            if cajas:
                x, y, w, h = (st.median(c[k] for c in cajas) for k in range(4))
                a0, a1 = plantilla["arriba_x"]
                b0, b1 = plantilla["abajo_x"]
                xa0, xa1 = max(0, x + a0 * w), x + a1 * w
                arriba = _caja((xa0 + xa1) / 2, y + h / 2, xa1 - xa0, ancho, alto)
                bw = min((b1 - b0) * w, h * PROPORCION)
                abajo = _caja(x + (b0 + b1) / 2 * w, y + h / 2, bw, ancho, alto)
                tramo = Tramo(t0, t1, "archivo", arriba, abajo)
        elif e == "dos":
            caras = [c for i in idx for c in _validas(muestras[i][1], alto)]
            sillas = sorted(_asientos(caras, ancho, len(idx)), key=lambda c: abs(c[0] + c[2] / 2 - ancho / 2))
            if len(sillas) >= 2:
                otra = max(sillas[1:], key=lambda c: c[2])
                tramo = Tramo(t0, t1, "dos", _panel_cara(sillas[0], ancho, alto), _panel_cara(otra, ancho, alto))
        plan.append(tramo)
    partida = sum(t.t1 - t.t0 for t in plan if t.tipo != "una")
    if partida < MIN_PARTIDA * duracion:
        return None
    return plan


def recorte_fijo(muestras: list[tuple[float, list[tuple]]], ancho: int, alto: int) -> list[tuple[float, int]] | None:
    """Respaldo del encuadre en los tramos de una persona: si el detector la encuentra en pocas muestras (el
    encuadre pide la mitad), una ventana fija centrada en la mediana de sus caras. None si no hubo ninguna."""
    from edicion_video.encuadre import ancho_recorte
    centros = [c[0] + c[2] / 2 for _, caras in muestras for c in caras]
    if not centros:
        return None
    cw = ancho_recorte(alto)
    return [(0.0, int(min(max(st.median(centros) - cw / 2, 0), ancho - cw)))]


def _grupos(plan: list[Tramo]) -> list[tuple[tuple, tuple, list[Tramo]]]:
    """Tramos partidos con la misma geometría (±2% del recorte) comparten rama del filtro; como mucho MAX_GRUPOS."""
    grupos: list[tuple[tuple, tuple, list[Tramo]]] = []
    for t in (t for t in plan if t.tipo != "una"):
        for arriba, abajo, lista in grupos:
            if all(abs(p - q) <= 0.02 * max(arriba[2], 1) for p, q in zip(arriba + abajo, t.arriba + t.abajo)):
                lista.append(t)
                break
        else:
            grupos.append((t.arriba, t.abajo, [t]))
    grupos.sort(key=lambda g: -sum(t.t1 - t.t0 for t in g[2]))
    for _, _, lista in grupos[MAX_GRUPOS:]:   # los que no entran van con el encuadre de siempre
        for t in lista:
            t.tipo = "una"
    return grupos[:MAX_GRUPOS]


def cuando(plan: list[Tramo]) -> str:
    """Expresión de FFmpeg verdadera en los tramos partidos (para el título en la costura)."""
    partes = [f"between(t,{t.t0:.3f},{t.t1 - 0.001:.3f})" for t in plan if t.tipo != "una"]
    return "+".join(partes) or "0"


def filtro(plan: list[Tramo], completo: str) -> str:
    """Filtro 1080×1920 (cadena sin etiqueta de entrada ni de salida, como el del encuadre): `completo` es el
    encuadre de siempre para los tramos de una persona y encima, en los tramos partidos, los dos paneles."""
    grupos = _grupos(plan)
    n = len(grupos)
    partes = [f"split={n + 1}[_pt]" + "".join(f"[_pp{g}]" for g in range(n)), f"[_pt]{completo}[_pc0]"]
    for g, (arriba, abajo, lista) in enumerate(grupos):
        (x1, y1, w1, h1), (x2, y2, w2, h2) = arriba, abajo
        enable = "+".join(f"between(t,{t.t0:.3f},{t.t1 - 0.001:.3f})" for t in lista)
        partes.append(
            f"[_pp{g}]split[_pa{g}][_pb{g}];"
            f"[_pa{g}]crop={w1}:{h1}:{x1}:{y1},scale=1080:{PANEL_ALTO},setsar=1[_pa{g}b];"
            f"[_pb{g}]crop={w2}:{h2}:{x2}:{y2},scale=1080:{PANEL_ALTO},setsar=1,"
            f"pad=1080:{PANEL_ALTO + FRANJA}:0:{FRANJA}:black[_pb{g}b];"
            f"[_pa{g}b][_pb{g}b]vstack=2[_pv{g}]")
        salida = "" if g == n - 1 else f"[_pc{g + 1}]"
        partes.append(f"[_pc{g}][_pv{g}]overlay=0:0:enable='{enable}'{salida}")
    return ";".join(partes)


# ── Junta las piezas ────────────────────────────────────────

def cortes_de_toma(video_path, inicio_s: float, duracion_s: float) -> list[float]:
    """Cambios de toma (segundos desde el inicio del clip), con el detector de escenas de FFmpeg."""
    proc = subprocess.run(
        ["ffmpeg", "-v", "info", "-ss", f"{inicio_s:.3f}", "-t", f"{duracion_s:.3f}", "-i", str(video_path),
         "-vf", "scale=320:-2,scdet=threshold=12", "-an", "-f", "null", "-"],
        capture_output=True, text=True, errors="replace", timeout=300)
    return [float(x) for x in re.findall(r"lavfi\.scd\.time:\s*([\d.]+)", proc.stderr)]


def partir(video_path, inicio_s: float, duracion_s: float, ancho: int, alto: int,
           canal: str | None = None, franja_inferior: float = 0.0,
           nicho: str | None = None) -> tuple[str, str, list[Tramo]] | None:
    """(filtro, expresión de los tramos partidos, plan) o None (apagada, fuente vertical o no conviene)."""
    if not activado(nicho) or not ancho or not alto or ancho <= alto:
        return None
    from edicion_video import encuadre
    try:
        muestras = encuadre.detectar_caras(video_path, inicio_s, duracion_s)
        util = encuadre.alto_util(alto, franja_inferior)
        if util < alto:
            muestras = [(t, [c for c in caras if c[1] + c[3] / 2 < util]) for t, caras in muestras]
        plantilla = plantilla_del_canal(canal)
        recuadros = (detectar_recuadros(video_path, inicio_s, duracion_s, plantilla, encuadre.PASO_S)
                     if plantilla else None)
        plan = planear(muestras, recuadros, plantilla, ancho, util, duracion_s, paso=encuadre.PASO_S)
        if plan is None:
            print("         Partida : no hay planos de dos ni montaje suficientes → encuadre de siempre")
            return None
        plan = planear(muestras, recuadros, plantilla, ancho, util, duracion_s,
                       cortes_de_toma(video_path, inicio_s, duracion_s), encuadre.PASO_S) or plan
        # Tramos de una persona: el encuadre 4:5 de siempre, calculado solo con sus muestras y sin las caras que
        # aquí no cuentan (los afiches de la pared hacían creer que había dos personas lejos y lo apagaban)
        solas = [(t, _validas(caras, util)) for t, caras in muestras
                 if any(x.tipo == "una" and x.t0 <= t < x.t1 for x in plan)]
        keyframes = (encuadre.planificar(solas, ancho, util) if solas else None) or recorte_fijo(solas, ancho, util)
        completo = (encuadre.filtro(keyframes, [], util) if keyframes else
                    "split=2[_pbg][_pfg];[_pbg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
                    "gblur=sigma=20[_pbg2];[_pfg]scale=1080:1920:force_original_aspect_ratio=decrease[_pfg2];"
                    "[_pbg2][_pfg2]overlay=(W-w)/2:(H-h)/2")
        f = filtro(plan, completo)
    except ImportError as e:
        print(f"         Partida : sin detector de caras ({e}) → encuadre de siempre")
        return None
    except Exception as e:   # noqa: BLE001 — la pantalla partida nunca rompe un clip
        print(f"         Partida : falló ({type(e).__name__}: {e}) → encuadre de siempre")
        return None
    resumen = ", ".join(f"{t.tipo} {t.t1 - t.t0:.0f}s" for t in plan)
    print(f"         Partida : {resumen}" + (f" · plantilla {plantilla['nombre']}" if plantilla else ""))
    return f, cuando(plan), plan
