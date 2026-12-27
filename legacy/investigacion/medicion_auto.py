"""
medicion_auto.py — CLIP-157: mide solo cada clip publicado a los 2 y a los 7 días, para comparar clips de la misma edad.

El panel llama a `pasada` cada hora (`app/services/medicion.py`). La edad se calcula sin red (la fecha va dentro del id
del video de TikTok; la de YouTube está en la base de publicación), así solo se consulta lo que toca medir. Las filas
van al mismo `metricas_publicados.jsonl` de `medir_publicados`, con `hito` (2 o 7). Facebook no se mide: no tiene
lectura pública sin cuenta.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from investigacion import comun
from investigacion import medir_publicados as mp

# hito → edad en días [desde, hasta) en la que se mide. Si la PC estuvo apagada, vale mientras siga en la ventana:
# más tarde ya no se compararía con los demás.
HITOS = {2: (2.0, 4.0), 7: (7.0, 12.0)}
ENLAZAR_CADA_H = 12
ESPERA_REINTENTO_H = 4
MAX_INTENTOS = 6          # por clip y hito: un video borrado o privado no se consulta para siempre
FALLOS_SEGUIDOS = 3       # con tantos seguidos, la plataforma está limitando: se la deja descansar
MAX_POR_PASADA = 40
PAUSA_S = 4.0


def _ruta_estado(nicho: str) -> Path:
    from core.config_local import ruta
    return ruta("CLIPEO_MEDICION", mp.LEGACY.parent / "data" / "medicion") / f"{nicho}.json"


def _leer_estado(nicho: str) -> dict:
    try:
        return json.loads(_ruta_estado(nicho).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _guardar_estado(nicho: str, estado: dict) -> None:
    ruta = _ruta_estado(nicho)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    temporal.replace(ruta)


def _hace_menos(iso: str | None, horas: float, ahora: datetime) -> bool:
    return bool(iso) and ahora - datetime.fromisoformat(iso) < timedelta(hours=horas)


def leer_filas(nicho: str) -> list[dict]:
    archivo = comun.carpeta_nicho(nicho) / "metricas_publicados.jsonl"
    filas = []
    for linea in archivo.read_text(encoding="utf-8").splitlines() if archivo.exists() else []:
        try:
            filas.append(json.loads(linea))
        except json.JSONDecodeError:   # vacía o a medio escribir
            continue
    return filas


def fechas_youtube(nicho: str, base: Path | None = None) -> dict[str, datetime]:
    base = base or mp._base_publicacion()
    if not base.exists():
        return {}
    conn = sqlite3.connect(str(base))
    try:
        return {f"{s}/{c}": datetime.fromisoformat(e).astimezone(timezone.utc) for s, c, e in conn.execute(
            "SELECT session_id, clip_id, enviada_en FROM publicaciones WHERE plataforma='youtube' AND nicho=? "
            "AND estado='en_bandeja' AND enviada_en IS NOT NULL", (nicho,))}
    finally:
        conn.close()


def publicado_en(p: dict, youtube: dict[str, datetime]) -> datetime | None:
    """Cuándo se publicó, sin consultar la plataforma. Puro."""
    if p["plataforma"] == "tiktok":
        video = p["url"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
        # los primeros 32 bits del id de TikTok son la fecha (segundos)
        return datetime.fromtimestamp(int(video) >> 32, tz=timezone.utc) if video.isdigit() else None
    return youtube.get(p["clave"])


def hito_de(edad: float | None) -> int | None:
    return next((h for h, (desde, hasta) in HITOS.items() if edad is not None and desde <= edad < hasta), None)


def hechos(filas: list[dict]) -> set[tuple[str, str, int]]:
    """(plataforma, clave, hito) ya medidos, también con las mediciones a mano de esa edad. Puro."""
    salida = set()
    for f in filas:
        hito = f.get("hito") or hito_de(f.get("edad_dias"))
        if hito and f.get("vistas") is not None:
            salida.add((f["plataforma"], f["clave"], hito))
    return salida


def pendientes(publicados: list[dict], youtube: dict[str, datetime], filas: list[dict], ahora: datetime) -> list[dict]:
    """Lo que toca medir ahora, primero lo que está más cerca de salir de su ventana. Puro."""
    ya, lista = hechos(filas), []
    for p in publicados:
        fecha = publicado_en(p, youtube)
        edad = (ahora - fecha).total_seconds() / 86400 if fecha else None
        hito = hito_de(edad)
        if hito and (p["plataforma"], p["clave"], hito) not in ya:
            lista.append({**p, "hito": hito, "edad": round(edad, 2), "queda": HITOS[hito][1] - edad})
    return sorted(lista, key=lambda x: x["queda"])


def _enlazar(nicho: str, base: Path | None) -> str | None:
    """Enlaza los videos de TikTok publicados desde la app (CLIP-69). Devuelve el aviso si falla."""
    from investigacion.enlazar_tiktok import enlazar, perfil
    if not perfil(nicho):
        return None
    return enlazar(nicho, base=base).get("error")


def pasada(nicho: str, base: Path | None = None, stream_data: Path | None = None, ahora: datetime | None = None,
           metricas: Callable[[str], dict | None] = mp.metricas, enlazar: Callable = _enlazar,
           esperar: Callable[[float], bool | None] = time.sleep) -> int:
    """Una revisión del nicho. Devuelve cuántos clips midió. `esperar` devuelve True para cortar (panel cerrándose)."""
    ahora = ahora or datetime.now(timezone.utc)
    estado = _leer_estado(nicho)
    fallos, descanso, avisos = estado.get("fallos") or {}, estado.get("descanso") or {}, []

    espera_enlace = ESPERA_REINTENTO_H if estado.get("aviso_enlace") else ENLAZAR_CADA_H
    if not _hace_menos(estado.get("enlazado"), espera_enlace, ahora):
        try:
            error = enlazar(nicho, base)
        except Exception as e:  # noqa: BLE001 — sin enlaces nuevos se mide lo ya enlazado
            error = str(e) or type(e).__name__
        if error:
            print(f"[MEDICION] {nicho}: {error[:200]}")
            error = f"no se pudieron buscar videos nuevos en TikTok; se reintenta en unas {ESPERA_REINTENTO_H} horas"
        estado.update(enlazado=ahora.isoformat(), aviso_enlace=error)

    toca = pendientes(mp.publicados(nicho, base), fechas_youtube(nicho, base), leer_filas(nicho), ahora)
    vigentes = {f"{p['plataforma']}|{p['clave']}|{p['hito']}" for p in toca}
    fallos = {k: v for k, v in fallos.items() if k in vigentes}
    primeros = mp.con_prioridad(nicho, base) if toca else set()
    seguidos: dict[str, int] = {}
    medidos = consultas = 0
    for p in toca:
        plataforma, clave = p["plataforma"], f"{p['plataforma']}|{p['clave']}|{p['hito']}"
        previo = fallos.get(clave) or {}
        if (_hace_menos(descanso.get(plataforma), ESPERA_REINTENTO_H, ahora) or previo.get("n", 0) >= MAX_INTENTOS
                or _hace_menos(previo.get("ultimo"), ESPERA_REINTENTO_H, ahora)):
            continue
        if consultas >= MAX_POR_PASADA or (consultas and esperar(PAUSA_S)):
            break
        consultas += 1
        try:
            m = metricas(p["url"])
        except Exception:  # noqa: BLE001 — sin red o tiempo agotado: cuenta como fallo y se reintenta
            m = None
        if m is None or m.get("vistas") is None:
            fallos[clave] = {"n": previo.get("n", 0) + 1, "ultimo": ahora.isoformat()}
            seguidos[plataforma] = seguidos.get(plataforma, 0) + 1
            if seguidos[plataforma] >= FALLOS_SEGUIDOS:
                descanso[plataforma] = ahora.isoformat()
            continue
        if m.get("edad_dias") is None:   # YouTube a veces no la entrega
            m = {**m, "edad_dias": p["edad"]}
        seguidos[plataforma] = 0
        fallos.pop(clave, None)
        descanso.pop(plataforma, None)
        mp.guardar(nicho, [mp.fila(p, m, stream_data or mp._stream_data(), primeros, hito=p["hito"])])
        medidos += 1

    for plataforma, desde in descanso.items():
        if _hace_menos(desde, ESPERA_REINTENTO_H, ahora):
            nombre = "TikTok" if plataforma == "tiktok" else "YouTube"
            avisos.append(f"{nombre} no respondió: se reintenta en unas {ESPERA_REINTENTO_H} horas")
    if medidos:
        estado["ultima_medicion"] = datetime.now(timezone.utc).isoformat()
    estado.update(revisado=ahora.isoformat(), fallos=fallos, descanso=descanso, avisos=avisos)
    _guardar_estado(nicho, estado)
    return medidos


def resumen(nicho: str, base: Path | None = None, ahora: datetime | None = None) -> dict:
    """Lo que muestra el panel (Negocio): no consulta ninguna plataforma."""
    ahora = ahora or datetime.now(timezone.utc)
    estado, filas = _leer_estado(nicho), leer_filas(nicho)
    ya = hechos(filas)
    toca = pendientes(mp.publicados(nicho, base), fechas_youtube(nicho, base), filas, ahora)
    avisos = list(estado.get("avisos") or [])
    if estado.get("aviso_enlace"):
        avisos.append(estado["aviso_enlace"])
    ultima = max((f["medido"] for f in filas if f.get("medido")), default=None)
    return {"revisado": estado.get("revisado"), "ultima_medicion": ultima, "pendientes": len(toca), "avisos": avisos,
            "medidos": {str(h): sum(1 for x in ya if x[2] == h) for h in HITOS}}
