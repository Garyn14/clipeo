"""
test_kick_vod.py — CLIP-93: directos grabados de Kick con la API web actual. Sin red: `_pedir` simulado.
"""

from datetime import datetime, timezone

import pytest

from captura import kick_vod as kv

NUEVOS = [
    {"id": "01a21b84-7fb0-7e7b-a28d-3a1998627af4", "title": "Transmisión en directo de FritzSport", "is_live": False,
     "status": "public", "duration": 2676, "start_time": "2026-11-27T05:39:58Z",
     "original_expires_at": "2026-12-04T05:39:58Z", "thumbnail": {"src": "https://web.kick.com/t.jpg"}},
    {"id": "01a2-privado", "title": "x", "is_live": False, "status": "private", "duration": 10,
     "start_time": "2026-11-26T00:00:00Z"},
    {"id": "01a2-vivo", "title": "En vivo", "is_live": True, "status": "public", "duration": 0,
     "start_time": "2026-11-28T00:00:00Z"},
]
VIEJOS = [{"start_time": "2026-11-27 05:39:58", "video": {"uuid": "89c7e7e7-beaf-44e7-a351-63407f8ec211"}}]


@pytest.fixture
def kick(monkeypatch):
    llamadas = []

    def pedir(url, cuerpo=None):
        llamadas.append((url, cuerpo))
        if url.endswith("/api/v2/channels/fritzsport"):
            return {"id": 60093368, "slug": "fritzsport"}
        if url.endswith("/channels/60093368/videos"):
            return {"data": NUEVOS}
        if url.endswith("/api/v2/channels/fritzsport/videos"):
            return VIEJOS
        if url.endswith("/playback"):
            return {"playback_url": {"vod": "https://web.kick.com/api/v1/stream/manifest.m3u8?init=abc", "live": "x"}}
        raise kv.KickError("Kick respondió HTTP 404")
    monkeypatch.setattr(kv, "_pedir", pedir)
    return llamadas


def test_es_vod():
    assert kv.es_vod("https://kick.com/FritzSport/videos/01a21b84-7fb0-7e7b-a28d-3a1998627af4") == (
        "fritzsport", "01a21b84-7fb0-7e7b-a28d-3a1998627af4")
    assert kv.es_vod("https://kick.com/fritzsport") is None
    assert kv.es_vod("https://www.youtube.com/watch?v=abc") is None


def test_parsear_videos_solo_terminados_y_publicos():
    vids = kv.parsear_videos("fritzsport", NUEVOS)
    assert [v["id"] for v in vids] == ["01a21b84-7fb0-7e7b-a28d-3a1998627af4"]
    v = vids[0]
    assert v["duracion_s"] == 2676 and v["url"].endswith("/fritzsport/videos/01a21b84-7fb0-7e7b-a28d-3a1998627af4")
    assert v["publicado"] == datetime(2026, 11, 27, 5, 39, 58, tzinfo=timezone.utc)
    assert v["expira"].day == 4 and v["miniatura"] == "https://web.kick.com/t.jpg"


def test_traducir_id_viejo_por_hora_de_inicio():
    nuevos = kv.parsear_videos("fritzsport", NUEVOS)
    inicio = datetime(2026, 11, 27, 5, 40, 30, tzinfo=timezone.utc)          # 32 s de diferencia: mismo directo
    assert kv.traducir_id(inicio, nuevos) == "01a21b84-7fb0-7e7b-a28d-3a1998627af4"
    assert kv.traducir_id(datetime(2026, 11, 20, tzinfo=timezone.utc), nuevos) is None
    assert kv.traducir_id(None, nuevos) is None


def test_cuerpo_playback_como_el_reproductor_web():
    c = kv.cuerpo_playback("fritzsport", "01a2")
    assert set(c) == {"video_player", "video_session", "user_session"}
    assert c["video_session"]["url_path"] == "fritzsport/videos/01a2"        # sin la barra inicial
    assert c["user_session"]["gdpr"] == 0 and c["video_player"]["player"]["player_name"] == "web"


def test_preparar_descarga_con_id_nuevo(kick):
    fuente, meta = kv.preparar_descarga("https://kick.com/fritzsport/videos/01a21b84-7fb0-7e7b-a28d-3a1998627af4")
    assert fuente.startswith("https://web.kick.com/api/v1/stream/manifest.m3u8")
    assert meta["title"] == "Transmisión en directo de FritzSport" and meta["duration"] == 2676
    post = [c for u, c in kick if u.endswith("/playback")]
    assert post and post[0]["video_session"]["url_path"].endswith("01a21b84-7fb0-7e7b-a28d-3a1998627af4")


def test_preparar_descarga_traduce_el_id_viejo(kick):
    fuente, meta = kv.preparar_descarga("https://kick.com/fritzsport/videos/89c7e7e7-beaf-44e7-a351-63407f8ec211")
    assert meta["id"] == "01a21b84-7fb0-7e7b-a28d-3a1998627af4" and "manifest.m3u8" in fuente


def test_directo_borrado_da_error_claro(kick):
    with pytest.raises(kv.KickError, match="ya no está en Kick"):
        kv.preparar_descarga("https://kick.com/fritzsport/videos/00000000-0000-0000-0000-000000000000")


def test_pipeline_convierte_el_error_de_kick(monkeypatch):
    from captura import video_capture as vc

    def borrado(url):
        raise kv.KickError("el directo ya no está en Kick (Kick borra los directos grabados a los ~7 días)")
    monkeypatch.setattr(kv, "preparar_descarga", borrado)
    with pytest.raises(vc.DescargaError) as e:
        vc._preparar_kick("https://kick.com/fritzsport/videos/0000")
    assert e.value.reintentable is False and "ya no está en Kick" in str(e.value)

    def caido(url):
        raise kv.KickError("Kick no respondió (timeout)")
    monkeypatch.setattr(kv, "preparar_descarga", caido)
    with pytest.raises(vc.DescargaError) as e:
        vc._preparar_kick("https://kick.com/fritzsport/videos/0000")
    assert e.value.reintentable is True
