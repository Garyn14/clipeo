"""
review_actions.py — Aprobar / editar / descartar un clip ya cortado, vía API,
en vez del loop de terminal de revisar_clips.py / pipeline.py --revisar.

Reutiliza directo (no reimplementa) las mismas funciones que ya usa
revisar_clips.py: _guardar_evento_correccion, _guardar_evento_descarte
(pipeline.py) y cortar_item (edicion_video/agent4_video_cutter.py), la misma
función con que corta el pipeline: un clip editado conserva su estilo.
"""

import json
import logging
import os
import re
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from app.paths import PROJECT_ROOT, STREAM_DATA  # noqa: F401 — parcha sys.path antes de los imports de abajo
from pipeline import _load_config, _guardar_evento_correccion, _guardar_evento_descarte
from agentes import personas
from edicion_video import imagen_abajo
from edicion_video.agent4_video_cutter import (
    _detect_video_info, _duracion_video, cortar_item, nicho_de_sesion, video_de_sesion,
)
from core.utils import _timestamp_to_seconds
from investigacion.comun import registrar_correccion, registrar_publicado

from app.services import recortes
from app.services.clip_index import find_clip_entry, list_clips, load_clip_view, regenerate_contenido_final
from app.services.recortes import candado

log = logging.getLogger(__name__)


SIN_ORIGINAL = "El video original ya no está: este clip se puede publicar, pero no volver a cortar."


class ClipNotFoundError(Exception):
    pass


def _load_contenido(chunk_file: Path) -> list[dict]:
    return json.loads(chunk_file.read_text(encoding="utf-8")).get("contenido", [])


def _save_contenido(chunk_file: Path, contenido: list[dict]) -> None:
    chunk_file.write_text(
        json.dumps({"contenido": contenido}, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _registrar_correccion(session_dir: Path, clip_id: str, clip: dict, accion: str,
                          titulo_final: str | None = None, razon: str | None = None, **extra) -> None:
    """
    Tu decisión en la revisión vuelve al juez (investigacion/<nicho>/correcciones.jsonl):
    junto a la memoria del nicho, es su criterio. Nunca rompe la acción de revisión.
    """
    try:
        estado = json.loads((session_dir / "pipeline_estado.json").read_text(encoding="utf-8"))
        nicho = estado.get("config")
        if not nicho:
            return
        juez = clip.get("juez") or {}
        registrar_correccion(nicho, {
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "session_id": session_dir.name,
            "clip_id": clip_id,
            "accion": accion,
            # el título propuesto es el que estaba al momento de decidir (antes de editarlo)
            "juez": {"tipo": juez.get("tipo"), "fuerza": juez.get("fuerza", clip.get("score")),
                     "comercial": juez.get("comercial"),   # CLIP-68
                     "linea1": clip.get("texto_linea1"), "linea2": clip.get("texto_linea2")},
            "titulo_final": titulo_final,
            "razon": razon,
            **extra,
        })
    except (OSError, json.JSONDecodeError) as e:
        print(f"[REVISION] ⚠ no se pudo registrar la corrección de {clip_id}: {e}")


def _nicho(session_dir: Path) -> str | None:
    estado = json.loads((session_dir / "pipeline_estado.json").read_text(encoding="utf-8"))
    return estado.get("config")


def _encolar_en(plataforma: str, session_dir: Path, clip_id: str, clip: dict, nicho: str) -> None:
    from app.publicacion import cola, db
    from app.publicacion.texto import (
        metadatos_facebook, metadatos_youtube, texto_facebook, texto_tiktok, texto_youtube,
    )
    titulo = " / ".join(x for x in (clip.get("texto_linea1"), clip.get("texto_linea2")) if x) or None
    if plataforma == "youtube":
        metadatos = metadatos_youtube(clip)
        texto = texto_youtube(metadatos)
    elif plataforma == "facebook":
        metadatos = metadatos_facebook(clip)
        texto = texto_facebook(metadatos)
    else:
        metadatos, texto = None, texto_tiktok(clip)
    conn = db.conectar()
    try:
        cola.encolar(conn, session_dir.name, clip_id, nicho, str(session_dir / "clips" / f"{clip_id}.mp4"),
                     titulo, texto, plataforma=plataforma, metadatos=metadatos)
    finally:
        conn.close()


def _encolar_publicacion(session_dir: Path, clip_id: str, clip: dict) -> None:
    """Todo clip aprobado entra a la cola de su nicho en cada plataforma (TikTok, YouTube, Facebook).
    Cada cola por separado: si una falla, la otra entra igual. Nunca rompe la aprobación."""
    try:
        nicho = _nicho(session_dir)
    except Exception as e:
        print(f"[REVISION] ⚠ no se pudo encolar {clip_id} para publicar: {type(e).__name__}: {e}")
        return
    if not nicho:
        return
    from core import exclusion
    motivo = exclusion.motivo_fuente(clip.get("fuente"))   # CLIP-36 (R-01)
    if motivo:
        print(f"[REVISION] ⚠ {clip_id} no se encola: {motivo}")
        return
    from app.publicacion.db import PLATAFORMAS
    for plataforma in PLATAFORMAS:
        try:
            _encolar_en(plataforma, session_dir, clip_id, clip, nicho)
        except Exception as e:
            print(f"[REVISION] ⚠ no se pudo encolar {clip_id} en {plataforma}: {type(e).__name__}: {e}")


def copiar_cola_a_youtube(nicho: str) -> int:
    """Acción única de prueba: copia a la cola de YouTube, en el mismo orden, lo que hoy está
    en cola en TikTok para ese nicho (TikTok no cambia). Idempotente. Devuelve cuántos copió."""
    from app.publicacion import cola, db
    conn = db.conectar()
    try:
        en_tiktok = cola.listar(conn, nicho, "en_cola", plataforma="tiktok")
        ya = {(p["session_id"], p["clip_id"]) for p in cola.listar(conn, nicho, plataforma="youtube")}
    finally:
        conn.close()
    copiadas = 0
    for pub in en_tiktok:
        if (pub["session_id"], pub["clip_id"]) in ya:
            continue
        session_dir = STREAM_DATA / pub["session_id"]
        entrada = find_clip_entry(session_dir, pub["clip_id"])
        if not entrada:
            print(f"[PUBLICACION] ⚠ {pub['session_id']}/{pub['clip_id']} ya no está en su sesión — no se copia")
            continue
        _encolar_en("youtube", session_dir, pub["clip_id"], _load_contenido(entrada["chunk_file"])[entrada["pos"]], nicho)
        copiadas += 1
    return copiadas


def completar_textos_publicacion() -> int:
    """Publicaciones encoladas antes de que existiera `texto`: lo arma desde su sesión.
    Corre al arrancar el backend; las que no tienen copy quedan en NULL. Nunca rompe el arranque."""
    try:
        from app.publicacion import db
        from app.publicacion.texto import texto_tiktok
        conn = db.conectar()
        try:
            completadas = 0
            for fila in conn.execute(
                "SELECT id, session_id, clip_id FROM publicaciones WHERE texto IS NULL AND plataforma = 'tiktok'"
            ).fetchall():
                entrada = find_clip_entry(STREAM_DATA / fila["session_id"], fila["clip_id"])
                if not entrada:
                    continue
                texto = texto_tiktok(_load_contenido(entrada["chunk_file"])[entrada["pos"]])
                if texto:
                    conn.execute("UPDATE publicaciones SET texto = ? WHERE id = ? AND texto IS NULL",
                                 (texto, fila["id"]))
                    completadas += 1
            return completadas
        finally:
            conn.close()
    except Exception as e:
        print(f"[PUBLICACION] ⚠ no se pudieron completar los textos de TikTok: {type(e).__name__}: {e}")
        return 0


def _sacar_de_cola(session_dir: Path, clip_id: str, motivo: str) -> None:
    try:
        from app.publicacion import cola, db
        conn = db.conectar()
        try:
            remoto = cola.cancelar_por_clip(conn, session_dir.name, clip_id, motivo)
        finally:
            conn.close()
        if remoto:   # CLIP-108: estaba encargado al servicio remoto: cancelarlo allá cuanto antes
            from app.publicacion import motor
            motor.sincronizar_en_fondo()
    except Exception as e:
        print(f"[REVISION] ⚠ no se pudo sacar {clip_id} de la cola de publicación: {type(e).__name__}: {e}")


def _resolve(session_id: str, clip_id: str) -> tuple[Path, dict]:
    session_dir = STREAM_DATA / session_id
    entrada = find_clip_entry(session_dir, clip_id)
    if not entrada:
        raise ClipNotFoundError(clip_id)
    return session_dir, entrada


def _priorizar(session_dir: Path, clip_id: str, primero: bool = True) -> None:
    """CLIP-127: el clip recién aprobado va primero en sus colas; CLIP-160: o, si el operador lo desmarcó, queda fijo
    en su lugar. Nunca rompe la aprobación."""
    try:
        from app.publicacion import cola, db
        conn = db.conectar()
        try:
            if primero:
                cola.priorizar_clip(conn, session_dir.name, clip_id, True)
            else:
                cola.fijar_orden(conn, session_dir.name, clip_id)
        finally:
            conn.close()
    except Exception as e:
        print(f"[REVISION] ⚠ no se pudo dar prioridad a {clip_id}: {type(e).__name__}: {e}")


def approve_clip(session_id: str, clip_id: str, primero: bool | None = None) -> dict:
    """`primero` (CLIP-127): al inicio de la cola. None = lo que marcó el juez (tema del momento)."""
    with candado:
        return _aprobar(session_id, clip_id, primero)


def _aprobar(session_id: str, clip_id: str, primero: bool | None) -> dict:
    recortes.exigir_libre(session_id, clip_id)
    session_dir, entrada = _resolve(session_id, clip_id)

    clip_json_path = session_dir / "clips" / f"{clip_id}.json"
    if not clip_json_path.exists():
        raise ClipNotFoundError(clip_id)  # descartado o nunca cortado

    meta = json.loads(clip_json_path.read_text(encoding="utf-8"))
    meta["listo_para_publicar"] = True
    clip_json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    clip = _load_contenido(entrada["chunk_file"])[entrada["pos"]]
    tema = (clip.get("juez") or {}).get("del_momento")
    primero = bool(tema) if primero is None else primero
    _registrar_correccion(session_dir, clip_id, clip, "aprobado",
                          **({"del_momento": tema, "primero": primero} if tema or primero else {}))
    _encolar_publicacion(session_dir, clip_id, clip)
    if primero or tema:
        _priorizar(session_dir, clip_id, primero)
    recortes.olvidar(session_dir, clip_id)
    return load_clip_view(session_dir, entrada)


MODOS_TITULO = ("fijo", "fijo_inicial", "sin_texto")   # CLIP-139: todo el clip | solo al inicio | sin título


class EdicionInvalidaError(ValueError):
    pass


def _clip_editado(clip: dict, l1: str, l2: str, inicio: str, fin: str, modo_titulo: str | None,
                  imagenes: list[dict] | None = None) -> dict:
    """La entrada del clip con los cambios del operador; el resto (mood, layout, persona, montaje…) se conserva. Si
    cambia el tramo, un montaje de varios tramos pasa a ser un corte simple y el momento de énfasis se corre con él."""
    if modo_titulo is not None and modo_titulo not in MODOS_TITULO:
        raise EdicionInvalidaError(f"modo de título inválido: {modo_titulo!r}")
    nuevo = json.loads(json.dumps(clip))
    nuevo["texto_linea1"], nuevo["texto_linea2"] = l1, l2
    if modo_titulo is not None:
        nuevo["estilo_texto"] = modo_titulo
    if imagenes is not None:   # CLIP-144: None = no se tocó; [] = quitar las fotos
        nuevo.pop("imagenes", None)
        if imagenes:
            nuevo["imagenes"] = imagenes
    rango = nuevo.setdefault("rango_original", {})
    antes_ini, antes_fin = rango.get("inicio") or "0:00", rango.get("fin") or "0:00"
    ini_s, fin_s = _timestamp_to_seconds(inicio), _timestamp_to_seconds(fin)
    if (ini_s, fin_s) != (_timestamp_to_seconds(antes_ini), _timestamp_to_seconds(antes_fin)):
        nuevo.pop("segmentos", None)
        nuevo.pop("duracion_total", None)
        enfasis = rango.get("momento_enfasis_seg")
        if enfasis is not None:
            corrido = enfasis + _timestamp_to_seconds(antes_ini) - ini_s
            rango["momento_enfasis_seg"] = corrido if 0 <= corrido <= fin_s - ini_s else None
        rango.update(inicio=inicio, fin=fin, duracion_segundos=fin_s - ini_s)
    return nuevo


def _preparar_edicion(
    session_id: str, clip_id: str, canal_id: str | None,
    texto_linea1: str | None, texto_linea2: str | None,
    inicio: str | None, fin: str | None, modo_titulo: str | None,
    imagenes: list[dict] | None,
) -> tuple[Path, list[str], Callable[[], dict]]:
    """Valida la edición y saca el clip de la cola. Devuelve (sesión, título nuevo, lo que corta y guarda)."""
    session_dir, entrada = _resolve(session_id, clip_id)
    clip  = _load_contenido(entrada["chunk_file"])[entrada["pos"]]
    rango = clip.setdefault("rango_original", {})

    l1 = texto_linea1 if texto_linea1 is not None else clip.get("texto_linea1", "")
    l2 = texto_linea2 if texto_linea2 is not None else clip.get("texto_linea2", "")
    nuevo_inicio = inicio if inicio is not None else rango.get("inicio", "")
    nuevo_fin    = fin    if fin    is not None else rango.get("fin", "")
    video_path = video_de_sesion(session_dir)
    if not video_path:
        raise FileNotFoundError(SIN_ORIGINAL)
    if imagenes:
        imagenes = _imagenes_validas(imagenes, video_path)
    nuevo = _clip_editado(clip, l1, l2, nuevo_inicio, nuevo_fin, modo_titulo, imagenes)

    clip_path = session_dir / "clips" / f"{clip_id}.mp4"
    meta_path = session_dir / "clips" / f"{clip_id}.json"
    chunk_dir = session_dir / "chunks" / entrada["chunk_file"].stem   # ahí vive palabras.json
    try:
        meta_previa = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta_previa = {}

    # queda sin aprobar desde ya: que no salga publicado el video viejo mientras se corta el nuevo
    _sacar_de_cola(session_dir, clip_id, "clip editado en la revisión (hay que volver a aprobarlo)")
    if meta_previa.get("listo_para_publicar"):
        meta_previa["listo_para_publicar"] = False
        meta_path.write_text(json.dumps(meta_previa, ensure_ascii=False, indent=2), encoding="utf-8")

    def cortar_y_guardar() -> dict:
        # se corta aparte y se cambia al final: si falla, el clip queda como estaba
        aparte = session_dir / "clips" / f".recorte_{clip_id}"
        shutil.rmtree(aparte, ignore_errors=True)
        aparte.mkdir(parents=True)
        try:
            ok, meta = cortar_item(nuevo, video_path, aparte / clip_path.name, chunk_dir if chunk_dir.is_dir() else session_dir,
                                   nicho=nicho_de_sesion(session_dir), estilo_titulo=meta_previa.get("estilo_titulo"))
            if not ok:
                raise RuntimeError("el corte con FFmpeg falló. El clip quedó como estaba, sin aprobar.")
            config, _ = _load_config(canal_id)
            with candado:
                # CLIP-183: se vuelve a leer, porque otro clip del mismo trozo pudo cambiar mientras este se cortaba
                contenido = _load_contenido(entrada["chunk_file"])
                actual = contenido[entrada["pos"]]
                final = _clip_editado(actual, l1, l2, nuevo_inicio, nuevo_fin, modo_titulo, imagenes)
                if (l1, l2) != (clip.get("texto_linea1", ""), clip.get("texto_linea2", "")):
                    # CLIP-166: un nombre corregido en el título se corrige también en las descripciones (al aprobar van a la cola)
                    antes = " ".join(x for x in (clip.get("texto_linea1"), clip.get("texto_linea2")) if x)
                    faltan = personas.corregir_textos(final, antes, " ".join(x for x in (l1, l2) if x), config.get("personas") or [])
                    final.pop("nombres_pendientes", None)
                    if faltan:
                        final["nombres_pendientes"] = faltan
                final["publicar"] = True
                final.pop("revision_descartado", None)  # un edit "resucita" un clip previamente descartado
                _poner_video(aparte / clip_path.name, clip_path)
                contenido[entrada["pos"]] = final
                _save_contenido(entrada["chunk_file"], contenido)
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                regenerate_contenido_final(session_dir)
        finally:
            shutil.rmtree(aparte, ignore_errors=True)
        try:
            _guardar_evento_correccion(clip, l1, l2, nuevo_inicio, nuevo_fin, session_dir, config)
        except Exception as e:  # noqa: BLE001 — el clip ya quedó bien: que no salga como fallido
            log.warning("No se pudo anotar la corrección de %s: %s", clip_id, e)
        if (l1, l2) != (clip.get("texto_linea1", ""), clip.get("texto_linea2", "")):
            _registrar_correccion(session_dir, clip_id, dict(clip), "editado",
                                  titulo_final=" / ".join(x for x in (l1, l2) if x))
        return load_clip_view(session_dir, entrada)

    return session_dir, [l1, l2], cortar_y_guardar


def _poner_video(nuevo: Path, destino: Path) -> None:
    """En Windows no se puede reemplazar un video que el reproductor está leyendo en ese instante: se insiste un poco."""
    if not nuevo.exists():
        raise RuntimeError("el corte no dejó ningún video. El clip quedó como estaba, sin aprobar.")
    for intento in range(10):
        try:
            os.replace(nuevo, destino)
            return
        except PermissionError:
            if intento == 9:
                raise RuntimeError("el video está abierto en otro programa. Ciérralo y vuelve a guardar.") from None
            time.sleep(0.5)


def edit_clip(
    session_id: str, clip_id: str, canal_id: str | None,
    texto_linea1: str | None, texto_linea2: str | None,
    inicio: str | None, fin: str | None, modo_titulo: str | None = None,
    imagenes: list[dict] | None = None,
) -> dict:
    """CLIP-183: responde enseguida, con el clip marcado como "cortando"; el corte sigue en un hilo (recortes.py)."""
    with candado:
        recortes.exigir_libre(session_id, clip_id)
        session_dir, titulo, cortar = _preparar_edicion(session_id, clip_id, canal_id, texto_linea1, texto_linea2,
                                                        inicio, fin, modo_titulo, imagenes)
        recortes.lanzar(session_dir, clip_id, titulo, cortar)
        return load_clip_view(session_dir, _resolve(session_id, clip_id)[1])


# ── CLIP-144: foto abajo ─────────────────────────────────────────────────────────────────────────

def _imagenes_validas(imagenes: list[dict], video_path: Path) -> list[dict]:
    try:
        return imagen_abajo.validar(imagenes, _duracion_video(video_path))
    except imagen_abajo.ImagenInvalidaError as e:
        raise EdicionInvalidaError(str(e)) from e


def _video_del_clip(session_id: str, clip_id: str) -> tuple[Path, dict]:
    """(video de la sesión, entrada del clip)."""
    session_dir, entrada = _resolve(session_id, clip_id)
    video_path = video_de_sesion(session_dir)
    if not video_path:
        raise FileNotFoundError(SIN_ORIGINAL)
    return video_path, _load_contenido(entrada["chunk_file"])[entrada["pos"]]


def tramos_del_clip(clip: dict, video_path: Path) -> list[list[float]]:
    """[[desde, hasta]] del video que suenan en el clip, en orden, con el arranque real del corte (CLIP-41)."""
    from edicion_video.nitidez import desfase_corte
    rango = clip.get("rango_original") or {}
    crudos = clip.get("segmentos") or [{"inicio": rango.get("inicio") or "0:00", "fin": rango.get("fin") or "0:00"}]
    tramos = [[float(_timestamp_to_seconds(s["inicio"])), float(_timestamp_to_seconds(s["fin"]))] for s in crudos]
    tramos[0][0] += desfase_corte(video_path, *tramos[0])
    return tramos


def info_imagen(session_id: str, clip_id: str) -> dict:
    """Lo que necesita el editor de fotos: si se puede usar en este clip y cómo pasar del clip al video."""
    video_path, clip = _video_del_clip(session_id, clip_id)
    nicho = nicho_de_sesion(_resolve(session_id, clip_id)[0])
    medidas = _detect_video_info(video_path)
    motivo = None
    if not imagen_abajo.activado(nicho):
        motivo = "La foto abajo está apagada: se enciende en Ajustes del cliente o en Configuración general."
    elif not medidas["has_letterbox"] or clip.get("layout_streaming"):
        motivo = "Por ahora la foto abajo solo va con video horizontal."
    return {"disponible": motivo is None, "motivo": motivo, "ancho": medidas["width"], "alto": medidas["height"],
            "duracion_video": _duracion_video(video_path), "tramos": tramos_del_clip(clip, video_path),
            "max_fotos": imagen_abajo.MAX_FOTOS, "proporcion": imagen_abajo.PROPORCION}


def cuadro(session_id: str, clip_id: str, t: float) -> bytes:
    """Un cuadro entero del video (JPG de hasta 1280 px de ancho) para elegir y recortar la foto."""
    video_path, _ = _video_del_clip(session_id, clip_id)
    with tempfile.TemporaryDirectory(prefix="clipeo_cuadro_") as carpeta:
        return imagen_abajo.extraer(video_path, max(0.0, t), Path(carpeta) / "cuadro.jpg", ancho=1280).read_bytes()


def cuadro_nitido(session_id: str, clip_id: str, t: float, x: float, y: float, ancho: float) -> float:
    """El segundo más nítido alrededor de `t`, mirando solo lo que está dentro del recorte."""
    video_path, _ = _video_del_clip(session_id, clip_id)
    [foto] = _imagenes_validas([{"t": t, "recorte": {"x": x, "y": y, "ancho": ancho}}], video_path)
    medidas = _detect_video_info(video_path)
    return imagen_abajo.nitido_cerca(
        video_path, foto["t"], imagen_abajo.caja(foto["recorte"], medidas["width"], medidas["height"]))


def discard_clip(session_id: str, clip_id: str, canal_id: str | None, razon: str | None,
                 motivo: str | None = None) -> None:
    with candado:
        _descartar(session_id, clip_id, canal_id, razon, motivo)


def _descartar(session_id: str, clip_id: str, canal_id: str | None, razon: str | None, motivo: str | None) -> None:
    recortes.exigir_libre(session_id, clip_id)
    session_dir, entrada = _resolve(session_id, clip_id)

    contenido = _load_contenido(entrada["chunk_file"])
    clip      = contenido[entrada["pos"]]

    if razon:
        config, _ = _load_config(canal_id)
        _guardar_evento_descarte(clip, razon, session_dir, config)

    _registrar_correccion(session_dir, clip_id, dict(clip), "descartado", razon=razon,
                          **({"motivo": motivo} if motivo else {}))
    _sacar_de_cola(session_dir, clip_id, "clip descartado en la revisión")
    clip["publicar"] = False
    clip["revision_descartado"] = True  # conserva el lugar en la numeración (ver clip_index.py)
    contenido[entrada["pos"]] = clip
    _save_contenido(entrada["chunk_file"], contenido)

    _borrar_archivos_clip(session_dir, clip_id)
    limpiar_restos_descartados(session_dir)
    recortes.olvidar(session_dir, clip_id)

    regenerate_contenido_final(session_dir)


def _borrar_archivos_clip(session_dir: Path, clip_id: str) -> bool:
    """
    CLIP-124: borra el .mp4 y el .json de un clip descartado. En Windows el archivo puede estar
    abierto (el reproductor de la tarjeta de Revisión lo tiene tomado) y unlink falla con
    PermissionError: eso no debe tumbar el descarte, que ya quedó guardado. El archivo queda
    pendiente y se reintenta en el próximo descarte o al finalizar la revisión.
    """
    limpio = True
    for ext in (".mp4", ".json"):
        ruta = session_dir / "clips" / f"{clip_id}{ext}"
        try:
            ruta.unlink(missing_ok=True)
        except OSError as e:
            limpio = False
            log.warning("No se pudo borrar %s (queda pendiente): %s", ruta, e)
    return limpio


def limpiar_restos_descartados(session_dir: Path) -> int:
    """Reintenta borrar los archivos de los clips ya descartados de la sesión. Devuelve cuántos quedan."""
    pendientes = 0
    for c in list_clips(session_dir):
        if c.get("descartado") and not _borrar_archivos_clip(session_dir, c["clip_id"]):
            pendientes += 1
    return pendientes


class RevisionIncompletaError(Exception):
    def __init__(self, pendientes: list[str]):
        super().__init__(f"{len(pendientes)} clip(s) sin decidir: {', '.join(pendientes)}")
        self.pendientes = pendientes


class RevisionNoDisponibleError(Exception):
    pass


def finalizar_revision(session_id: str) -> None:
    """
    Cierra el círculo "Revisión" → "Fin": exige que cada clip esté aprobado
    (listo_para_publicar) o descartado. Escribe pipeline_estado.json vía ChunkManager
    (mismo formato y escritura atómica que el pipeline).
    """
    from core.chunk_manager import ChunkManager
    from app.services import pipeline_runner

    session_dir = STREAM_DATA / session_id
    if pipeline_runner.run_activa(session_id):
        raise RevisionNoDisponibleError("La sesión tiene una corrida en curso")

    mgr = ChunkManager(session_dir)
    if not mgr.cargar_estado():
        raise RevisionNoDisponibleError("Sesión sin pipeline_estado.json")
    chunks = mgr._estado.get("chunks", {})
    if not chunks or any(c.get("estado") != "completado" for c in chunks.values()):
        raise RevisionNoDisponibleError("Hay chunks sin terminar — termina o reintenta esos pasos primero")

    pendientes = [
        c["clip_id"] for c in list_clips(session_dir)
        if not c["descartado"] and not c["listo_para_publicar"]
    ]
    if pendientes:
        raise RevisionIncompletaError(pendientes)

    limpiar_restos_descartados(session_dir)
    ahora = datetime.now().isoformat(timespec="seconds")
    mgr.actualizar_paso(None, "revision", estado="ok", fin=ahora, nota="revisado en la web")
    mgr.actualizar_paso(None, "fin", estado="ok", fin=ahora)


# ── CLIP-33: link del video publicado ────────────────────────────────────────────────────────────
_PATRONES_LINK = [
    ("tiktok", re.compile(r"tiktok\.com/@[^/]+/video/(\d+)")),
    ("youtube", re.compile(r"youtube\.com/shorts/([\w-]{6,})")),
    ("youtube", re.compile(r"youtu\.be/([\w-]{6,})")),
    ("youtube", re.compile(r"youtube\.com/watch\?(?:.*&)?v=([\w-]{6,})")),
]


class LinkInvalidoError(ValueError):
    pass


def video_de_link(url: str) -> tuple[str, str]:
    """(plataforma, video_id) de un link de TikTok o YouTube; LinkInvalidoError si no se reconoce."""
    for plataforma, patron in _PATRONES_LINK:
        m = patron.search(url or "")
        if m:
            return plataforma, m.group(1)
    raise LinkInvalidoError("Pega el link completo del video (TikTok: …/@cuenta/video/123…; YouTube: …/shorts/…)")


def registrar_link_publicado(session_id: str, clip_id: str, url: str) -> dict:
    """Guarda en el clip el link del video publicado y lo registra para la evaluación (etiqueta por audiencia)."""
    session_dir, entrada = _resolve(session_id, clip_id)
    plataforma, video_id = video_de_link(url.strip())
    with candado:
        contenido = _load_contenido(entrada["chunk_file"])
        contenido[entrada["pos"]].setdefault("publicado", {})[plataforma] = {"url": url.strip(), "video_id": video_id}
        _save_contenido(entrada["chunk_file"], contenido)
    nicho = _nicho(session_dir)
    if nicho:
        registrar_publicado(nicho, {"fecha": datetime.now().isoformat(timespec="seconds"),
                                    "session_id": session_dir.name, "clip_id": clip_id,
                                    "plataforma": plataforma, "video_id": video_id, "url": url.strip()})
    return load_clip_view(session_dir, entrada)
