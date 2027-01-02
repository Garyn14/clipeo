"""
unir_flv.py — CLIP-156: une las tomas FLV de un directo grabado en la nube, sin recodificar y sin repetir segundos.

Cada toma es una conexión con TikTok. Al conectar, el servidor manda también unos segundos anteriores, y las partes de
la nube se solapan a propósito: por eso dos tomas seguidas comparten video. Un FLV es una lista de etiquetas con su
hora (ms), así que la unión se hace a nivel de etiquetas:

- **Solape:** se busca un cuadro clave que esté en las dos tomas (misma hora y mismo tamaño) y se corta justo ahí;
  si no hay ninguno, se corta por la hora. Solo si se pisan menos de SOLAPE_MAX_MS y el video tiene la misma
  configuración: si no, son transmisiones distintas.
- **Hueco o reloj reiniciado** (el streamer se reconectó): se pega a continuación, sin descartar nada.

La salida va en trozos de la duración pedida, cortados en un cuadro clave (si no, el trozo empezaría en negro).

- **Cambio de resolución** (CLIP-161): con mala señal, TikTok la cambia cada pocos segundos. El trozo sigue abierto y
  lleva la configuración nueva adentro; `tramos` dice qué cambios tiene. Con más de uno no se puede copiar tal cual a un
  MP4: quien lo convierte tiene que llevarlo a una sola medida (`medida_comun`).
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

AUDIO, VIDEO = 8, 9
SOLAPE_MAX_MS = 60_000
PASO_MS = 40                       # separación al pegar dos tomas sin solape (un cuadro a 25 fps)
CABECERA = b"FLV\x01\x05\x00\x00\x00\x09\x00\x00\x00\x00"   # audio y video


def leer_etiquetas(ruta: Path) -> Iterator[tuple[int, int, bytes]]:
    """(tipo, ms, datos) de cada etiqueta de audio o video. Una etiqueta cortada al final se ignora."""
    with open(ruta, "rb") as f:
        cabecera = f.read(9)
        if len(cabecera) < 9 or cabecera[:3] != b"FLV":
            return
        f.seek(struct.unpack(">I", cabecera[5:9])[0] + 4)
        while True:
            h = f.read(11)
            if len(h) < 11:
                return
            tipo, largo = h[0] & 0x1F, int.from_bytes(h[1:4], "big")
            datos = f.read(largo)
            if len(datos) < largo or len(f.read(4)) < 4:
                return
            if tipo in (AUDIO, VIDEO) and datos:
                yield tipo, int.from_bytes(h[4:7], "big") | h[7] << 24, datos


def es_configuracion(tipo: int, datos: bytes) -> bool:
    """Cabecera de decodificación (H.264/HEVC o AAC), no contenido."""
    if len(datos) < 2 or datos[1] != 0:
        return False
    return datos[0] & 0x0F in (7, 12) if tipo == VIDEO else datos[0] >> 4 == 10


def es_clave(tipo: int, datos: bytes) -> bool:
    return tipo == VIDEO and datos[0] >> 4 & 0x07 == 1 and not es_configuracion(tipo, datos)


def _etiqueta(tipo: int, ms: int, datos: bytes) -> bytes:
    ms = max(0, ms)
    return (bytes([tipo]) + len(datos).to_bytes(3, "big") + (ms & 0xFFFFFF).to_bytes(3, "big")
            + bytes([ms >> 24 & 0xFF]) + b"\0\0\0" + datos + (len(datos) + 11).to_bytes(4, "big"))


@dataclass
class Tramo:
    """Lo que se usa de una toma: de `desde` (incluido) a `hasta` (excluido), corrido `ajuste` ms."""
    ruta: Path
    claves: dict[int, int] = field(default_factory=dict)   # ms → tamaño del cuadro clave
    config: bytes = b""           # con otra configuración de video no puede ser la misma transmisión
    ultimo: int = 0
    desde: int = 0
    hasta: int | None = None
    ajuste: int = 0


def _indexar(ruta: Path) -> Tramo:
    t = Tramo(ruta)
    for tipo, ms, datos in leer_etiquetas(ruta):
        if es_configuracion(tipo, datos):
            if tipo == VIDEO and not t.config:
                t.config = datos
            continue
        t.ultimo = max(t.ultimo, ms)
        if es_clave(tipo, datos):
            t.claves[ms] = len(datos)
    return t


def planear(tomas: list[Path]) -> list[Tramo]:
    plan: list[Tramo] = []
    for ruta in tomas:
        t = _indexar(ruta)
        if not t.claves:
            continue   # sin un cuadro clave no se puede ver nada
        primera = min(t.claves)
        if not plan:
            t.desde, t.ajuste = primera, -primera
            plan.append(t)
            continue
        previo = plan[-1]
        # Nunca se descarta más de SOLAPE_MAX_MS: ante la duda se repiten segundos, no se pierden.
        comun = None
        if t.config == previo.config and primera > previo.desde and 0 <= previo.ultimo - primera <= SOLAPE_MAX_MS:
            comun = next((ms for ms in sorted(t.claves) if previo.claves.get(ms) == t.claves[ms]), primera)
        if comun is not None:
            if t.ultimo <= previo.ultimo:
                continue   # ya está entera en la toma anterior
            previo.hasta, t.desde, t.ajuste = comun, comun, previo.ajuste
        else:
            t.desde, t.ajuste = primera, previo.ultimo + previo.ajuste + PASO_MS - primera
        plan.append(t)
    return plan


def _tramo(config: bytes, clave: bytes, ms: int, muestras: dict[bytes, bytes]) -> dict:
    return {"config": config, "clave": muestras.setdefault(config, clave), "inicio_ms": ms}


def unir(tomas: list[Path], destino: Path, trozo_ms: int) -> list[dict]:
    """Escribe `destino/trozo_NNN.flv`. Devuelve [{ruta, inicio_ms, fin_ms, tramos}] respecto del comienzo del directo.
    Cada tramo es {config, clave, inicio_ms}: desde cuándo rige esa configuración de video y un cuadro que la usa."""
    trozos: list[dict] = []
    config: dict[int, bytes] = {}
    escrita: dict[int, bytes] = {}
    muestras: dict[bytes, bytes] = {}   # un cuadro clave por configuración, no uno por cambio
    salida, base = None, 0
    try:
        for t in planear(tomas):
            for tipo, ms, datos in leer_etiquetas(t.ruta):
                if es_configuracion(tipo, datos):
                    config[tipo] = datos
                    continue
                if ms < t.desde or (t.hasta is not None and ms >= t.hasta):
                    continue
                fuera = ms + t.ajuste
                if es_clave(tipo, datos) and (salida is None or fuera - base >= trozo_ms):
                    if salida:
                        salida.close()
                    ruta = destino / f"trozo_{len(trozos) + 1:03d}.flv"
                    salida, base, escrita = open(ruta, "wb"), fuera, dict(config)
                    trozos.append({"ruta": ruta, "inicio_ms": fuera, "fin_ms": fuera,
                                   "tramos": [_tramo(config.get(VIDEO, b""), datos, fuera, muestras)]})
                    salida.write(CABECERA)
                    for clase in (VIDEO, AUDIO):
                        if clase in config:
                            salida.write(_etiqueta(clase, 0, config[clase]))
                if salida is None:
                    continue   # audio anterior al primer cuadro clave
                if tipo == VIDEO and config.get(VIDEO) != escrita.get(VIDEO):
                    if not es_clave(tipo, datos):
                        continue   # hasta el cuadro clave no se puede ver con la configuración nueva
                    salida.write(_etiqueta(VIDEO, fuera - base, config[VIDEO]))
                    escrita[VIDEO] = config[VIDEO]
                    trozos[-1]["tramos"].append(_tramo(config[VIDEO], datos, fuera, muestras))
                if tipo == AUDIO and AUDIO in config and escrita.get(AUDIO) != config[AUDIO]:
                    salida.write(_etiqueta(AUDIO, fuera - base, config[AUDIO]))
                    escrita[AUDIO] = config[AUDIO]
                salida.write(_etiqueta(tipo, fuera - base, datos))
                trozos[-1]["fin_ms"] = max(trozos[-1]["fin_ms"], fuera)
    finally:
        if salida:
            salida.close()
    return trozos


def _parametros(config: bytes) -> tuple[int, bytes]:
    """(bytes que ocupa cada largo, SPS y PPS con su largo delante) de una cabecera H.264 (avcC)."""
    avcc = config[5:]
    try:
        ancho, i, salida = (avcc[4] & 3) + 1, 5, b""
        for mascara in (0x1F, 0xFF):      # primero los SPS y después los PPS
            cuantos, i = avcc[i] & mascara, i + 1
            for _ in range(cuantos):
                largo = int.from_bytes(avcc[i:i + 2], "big")
                dato = avcc[i + 2:i + 2 + largo]
                if not largo or len(dato) < largo:
                    raise ValueError("configuración de video incompleta")
                salida += largo.to_bytes(ancho, "big") + dato
                i += 2 + largo
    except (IndexError, OverflowError) as e:
        raise ValueError("configuración de video incompleta") from e
    return ancho, salida


def configuracion_adentro(origen: Path, destino: Path) -> None:
    """CLIP-182: copia un FLV H.264 con una sola cabecera de video y, en cada cuadro clave, la configuración que le toca."""
    ancho = parametros = None
    with open(destino, "wb") as f:
        f.write(CABECERA)
        for tipo, ms, datos in leer_etiquetas(origen):
            if tipo == VIDEO and es_configuracion(tipo, datos):
                primera, anterior = ancho is None, ancho
                ancho, parametros = _parametros(datos)
                if not primera:
                    if ancho != anterior:
                        raise ValueError("cambia la forma de escribir los cuadros")
                    continue
            elif es_clave(tipo, datos):
                if parametros is None:
                    raise ValueError("video sin configuración")
                corte, largo = 5, int.from_bytes(datos[5:5 + ancho], "big")
                if len(datos) > 5 + ancho and datos[5 + ancho] & 0x1F == 9:      # el separador de cuadros va siempre primero
                    corte += ancho + largo
                datos = datos[:corte] + parametros + datos[corte:]
            f.write(_etiqueta(tipo, ms, datos))


def medida_comun(tramos: list[dict], fin_ms: int, medidas: dict[bytes, tuple[int, int]]) -> tuple[int, int]:
    """A qué (ancho, alto) llevar un trozo con varias resoluciones: la mayor de la proporción que más dura.
    Así un giro breve de la pantalla no cambia la forma de todo el trozo y no se achica nada."""
    dura: dict[float, int] = {}
    for t, siguiente in zip(tramos, [*(x["inicio_ms"] for x in tramos[1:]), fin_ms]):
        ancho, alto = medidas[t["config"]]
        forma = round(ancho / alto, 1)
        dura[forma] = dura.get(forma, 0) + siguiente - t["inicio_ms"]
    principal = max(dura, key=lambda f: dura[f])
    usadas = {medidas[t["config"]] for t in tramos}
    ancho, alto = max((m for m in usadas if round(m[0] / m[1], 1) == principal), key=lambda m: m[0] * m[1])
    return ancho // 2 * 2, alto // 2 * 2
