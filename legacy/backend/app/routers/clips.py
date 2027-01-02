from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.paths import STREAM_DATA
from app.services import clip_index, recortes, review_actions
from investigacion.comun import MOTIVOS_DESCARTE

router = APIRouter(prefix="/sessions/{session_id}/clips", tags=["clips"])


class RecorteBody(BaseModel):
    x: float
    y: float
    ancho: float


class ImagenBody(BaseModel):
    """CLIP-144: foto abajo. Tiempos en segundos del video de la sesión; desde y hasta vacíos = todo el clip."""
    t: float
    recorte: RecorteBody
    desde: float | None = None
    hasta: float | None = None


class ApproveBody(BaseModel):
    primero: bool | None = None   # CLIP-127: al inicio de la cola; None = lo que marcó el juez


class EditBody(BaseModel):
    canal_id: str | None = None
    texto_linea1: str | None = None
    texto_linea2: str | None = None
    inicio: str | None = None
    fin: str | None = None
    modo_titulo: str | None = None   # CLIP-139: fijo | fijo_inicial | sin_texto
    imagenes: list[ImagenBody] | None = None   # CLIP-144: sin el campo no se tocan; [] las quita


class PublicadoBody(BaseModel):
    url: str


class DiscardBody(BaseModel):
    canal_id: str | None = None
    razon: str | None = None    # comentario libre
    motivo: str | None = None   # CLIP-157: clave de comun.MOTIVOS_DESCARTE


@router.get("")
def get_clips(session_id: str):
    session_dir = STREAM_DATA / session_id
    if not session_dir.exists():
        raise HTTPException(404, "Sesión no encontrada")
    clips = clip_index.list_clips(session_dir)
    parecidos = _parecidos(session_dir)
    for c in clips:
        c["parecidos"] = parecidos.get(c["clip_id"], [])
    return clips


def _parecidos(session_dir) -> dict:
    """CLIP-82: clips de esta sesión que repiten un momento ya aprobado del mismo cliente (solo un aviso)."""
    import json
    import traceback

    from investigacion import repetidos
    try:
        nicho = json.loads((session_dir / "pipeline_estado.json").read_text(encoding="utf-8")).get("config")
        return repetidos.parecidos(nicho, session_dir, STREAM_DATA) if nicho else {}
    except Exception:  # noqa: BLE001 — el aviso nunca debe romper la revisión
        traceback.print_exc()
        return {}


@router.get("/{clip_id}/video")
def get_clip_video(session_id: str, clip_id: str):
    video_path = STREAM_DATA / session_id / "clips" / f"{clip_id}.mp4"
    if not video_path.exists():
        raise HTTPException(404, "Clip no encontrado")
    return FileResponse(video_path, media_type="video/mp4")


def _con_errores(accion, *args):
    try:
        return accion(*args)
    except review_actions.ClipNotFoundError:
        raise HTTPException(404, "Clip no encontrado")
    except review_actions.EdicionInvalidaError as e:
        raise HTTPException(422, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except RuntimeError as e:
        raise HTTPException(500, str(e))


@router.get("/{clip_id}/imagen")
def info_imagen(session_id: str, clip_id: str):
    return _con_errores(review_actions.info_imagen, session_id, clip_id)


@router.get("/{clip_id}/cuadro")
def cuadro(session_id: str, clip_id: str, t: float):
    return Response(_con_errores(review_actions.cuadro, session_id, clip_id, t), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600"})


@router.get("/{clip_id}/cuadro-nitido")
def cuadro_nitido(session_id: str, clip_id: str, t: float, x: float, y: float, ancho: float):
    return {"t": _con_errores(review_actions.cuadro_nitido, session_id, clip_id, t, x, y, ancho)}


@router.post("/{clip_id}/approve")
def approve(session_id: str, clip_id: str, body: ApproveBody | None = None):
    try:
        return review_actions.approve_clip(session_id, clip_id, body.primero if body else None)
    except recortes.RecorteEnMarchaError as e:
        raise HTTPException(409, str(e))
    except review_actions.ClipNotFoundError:
        raise HTTPException(404, "Clip no encontrado")


@router.post("/{clip_id}/edit")
def edit(session_id: str, clip_id: str, body: EditBody):
    try:
        return review_actions.edit_clip(
            session_id, clip_id, body.canal_id,
            body.texto_linea1, body.texto_linea2, body.inicio, body.fin, body.modo_titulo,
            None if body.imagenes is None else [i.model_dump() for i in body.imagenes],
        )
    except recortes.RecorteEnMarchaError as e:
        raise HTTPException(409, str(e))
    except review_actions.ClipNotFoundError:
        raise HTTPException(404, "Clip no encontrado")
    except review_actions.EdicionInvalidaError as e:
        raise HTTPException(422, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except RuntimeError as e:
        raise HTTPException(500, str(e))


@router.post("/{clip_id}/discard")
def discard(session_id: str, clip_id: str, body: DiscardBody):
    if body.motivo and body.motivo not in MOTIVOS_DESCARTE:
        raise HTTPException(422, f"motivo desconocido: {body.motivo}")
    try:
        review_actions.discard_clip(session_id, clip_id, body.canal_id, body.razon, body.motivo)
    except recortes.RecorteEnMarchaError as e:
        raise HTTPException(409, str(e))
    except review_actions.ClipNotFoundError:
        raise HTTPException(404, "Clip no encontrado")
    return {"ok": True}


@router.post("/{clip_id}/publicado")
def publicado(session_id: str, clip_id: str, body: PublicadoBody):
    """CLIP-33: el operador pega el link del video ya publicado (enlaza el clip con su resultado real)."""
    try:
        return review_actions.registrar_link_publicado(session_id, clip_id, body.url)
    except review_actions.ClipNotFoundError:
        raise HTTPException(404, "Clip no encontrado")
    except review_actions.LinkInvalidoError as e:
        raise HTTPException(422, str(e))
