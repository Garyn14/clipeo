"""CLIP-124: descartar un clip no falla si Windows tiene su video abierto."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.services import review_actions  # noqa: E402


def _clip(tmp_path, clip_id="clip_c001_06"):
    d = tmp_path / "clips"
    d.mkdir(exist_ok=True)
    for ext in (".mp4", ".json"):
        (d / f"{clip_id}{ext}").write_text("x")
    return tmp_path


def _bloquear(monkeypatch, nombre):
    original = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == nombre:
            raise PermissionError(32, "El proceso no tiene acceso al archivo")
        return original(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)


def test_borrar_con_video_bloqueado_no_lanza(tmp_path, monkeypatch):
    s = _clip(tmp_path)
    _bloquear(monkeypatch, "clip_c001_06.mp4")
    assert review_actions._borrar_archivos_clip(s, "clip_c001_06") is False
    assert (s / "clips" / "clip_c001_06.mp4").exists()        # queda pendiente
    assert not (s / "clips" / "clip_c001_06.json").exists()   # el resto sí se borra


def test_borrar_sin_bloqueo(tmp_path):
    s = _clip(tmp_path)
    assert review_actions._borrar_archivos_clip(s, "clip_c001_06") is True
    assert not list((s / "clips").iterdir())


def test_limpiar_restos_borra_solo_descartados(tmp_path, monkeypatch):
    s = _clip(tmp_path, "clip_c001_06")
    _clip(tmp_path, "clip_c001_07")
    monkeypatch.setattr(review_actions, "list_clips", lambda d: [
        {"clip_id": "clip_c001_06", "descartado": True},
        {"clip_id": "clip_c001_07", "descartado": False},
    ])
    assert review_actions.limpiar_restos_descartados(s) == 0
    assert not (s / "clips" / "clip_c001_06.mp4").exists()
    assert (s / "clips" / "clip_c001_07.mp4").exists()


def test_limpiar_restos_cuenta_los_bloqueados(tmp_path, monkeypatch):
    s = _clip(tmp_path)
    monkeypatch.setattr(review_actions, "list_clips", lambda d: [{"clip_id": "clip_c001_06", "descartado": True}])
    _bloquear(monkeypatch, "clip_c001_06.mp4")
    assert review_actions.limpiar_restos_descartados(s) == 1
