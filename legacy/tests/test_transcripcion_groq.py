"""
CLIP-130: selector de motor de transcripción (Colab / Groq) y motor Groq.
Sin red: la API de Groq se mockea con requests_mock.
"""

import json

import pytest

from transcripcion import video_transcriber as vt

LLAVE = "gsk_prueba_no_real"


@pytest.fixture(autouse=True)
def env_aislado(monkeypatch, tmp_path):
    for clave in ("TRANSCRIPCION_MOTOR", "GROQ_API_KEY", "GROQ_MODELO"):
        monkeypatch.delenv(clave, raising=False)
    env = tmp_path / ".env"
    monkeypatch.setattr(vt, "_ENV_PATH", env)
    monkeypatch.setattr(vt, "_ENV_PATH_RAIZ", tmp_path / "no_existe_raiz.env")
    return env


@pytest.fixture
def audio(tmp_path):
    p = tmp_path / "c001.mp3"
    p.write_bytes(b"ID3" + b"\0" * 1000)
    return p


def _respuesta_groq():
    return {
        "text": "hola gentita linda cómo están",
        "segments": [
            {"id": 0, "start": 0.0, "end": 2.0, "text": " hola gentita linda"},
            {"id": 1, "start": 2.5, "end": 4.0, "text": " cómo están"},
        ],
        "words": [
            {"word": "hola", "start": 0.1, "end": 0.4},
            {"word": "gentita", "start": 0.5, "end": 1.0},
            {"word": "linda", "start": 1.1, "end": 1.5},
            {"word": "cómo", "start": 2.6, "end": 2.9},
            {"word": "están", "start": 3.0, "end": 3.5},
        ],
    }


# ── Selector ──────────────────────────────────────────────────────────

def test_motor_por_defecto_es_colab():
    assert vt.motor_transcripcion() == "colab"


def test_motor_se_relee_del_env_en_cada_llamada(env_aislado):
    env_aislado.write_text("TRANSCRIPCION_MOTOR=groq\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "groq"
    env_aislado.write_text("TRANSCRIPCION_MOTOR=Colab\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "colab"


def test_motor_invalido_cae_a_colab(env_aislado):
    env_aislado.write_text("TRANSCRIPCION_MOTOR=whisper\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "colab"


def test_estado_transcripcion_groq_solo_mira_la_llave(env_aislado, monkeypatch):
    monkeypatch.setattr(vt, "colab_vivo", lambda timeout=10.0: pytest.fail("no debe tocar Colab"))
    env_aislado.write_text("TRANSCRIPCION_MOTOR=groq\n", encoding="utf-8")
    assert vt.estado_transcripcion() == {"motor": "groq", "vivo": False,
                                         "motivo": "falta GROQ_API_KEY en .env (Configuración → Transcripción)"}
    env_aislado.write_text(f"TRANSCRIPCION_MOTOR=groq\nGROQ_API_KEY={LLAVE}\n", encoding="utf-8")
    assert vt.estado_transcripcion() == {"motor": "groq", "vivo": True, "motivo": ""}


def test_estado_transcripcion_colab_usa_el_tunel(monkeypatch):
    monkeypatch.setattr(vt, "colab_vivo", lambda timeout=10.0: (False, "túnel caído"))
    assert vt.estado_transcripcion() == {"motor": "colab", "vivo": False, "motivo": "túnel caído"}


# ── Motor Groq ────────────────────────────────────────────────────────

def test_groq_devuelve_el_formato_de_colab_con_palabras(requests_mock, monkeypatch, audio):
    monkeypatch.setenv("GROQ_API_KEY", LLAVE)
    m = requests_mock.post(vt.GROQ_URL, json=_respuesta_groq())
    data = vt._transcribe_via_groq(audio)
    assert [s["text"] for s in data["segments"]] == ["hola gentita linda", "cómo están"]
    assert [w["word"] for w in data["segments"][0]["words"]] == ["hola", "gentita", "linda"]
    assert [w["word"] for w in data["segments"][1]["words"]] == ["cómo", "están"]
    pedido = m.last_request
    assert pedido.headers["Authorization"] == f"Bearer {LLAVE}"
    cuerpo = pedido.body.decode("utf-8", errors="replace")
    for esperado in ("whisper-large-v3", "verbose_json", "timestamp_granularities[]", 'name="language"'):
        assert esperado in cuerpo


def test_groq_sin_llave_no_se_reintenta(audio):
    with pytest.raises(vt.GroqError) as e:
        vt._transcribe_via_groq(audio)
    assert e.value.reintentable is False


@pytest.mark.parametrize("status, cuerpo, reintentable, texto", [
    (401, {"error": {"message": "Invalid API Key"}}, False, "rechazó la llave"),
    (429, {"error": {"message": "Rate limit reached ... on seconds of audio per hour (ASPH)"}}, True, "se reintenta"),
    (429, {"error": {"message": "Rate limit reached ... on seconds of audio per day (ASPD)"}}, False, "Cupo diario"),
    (413, {"error": {"message": "file too large"}}, False, "demasiado grande"),
    (503, {"error": {"message": "over capacity"}}, True, "503"),
    (400, {"error": {"message": "bad request"}}, False, "400"),
])
def test_groq_errores_http(requests_mock, monkeypatch, audio, status, cuerpo, reintentable, texto):
    monkeypatch.setenv("GROQ_API_KEY", LLAVE)
    requests_mock.post(vt.GROQ_URL, status_code=status, json=cuerpo)
    with pytest.raises(vt.GroqError) as e:
        vt._transcribe_via_groq(audio)
    assert e.value.reintentable is reintentable
    assert texto in str(e.value)
    assert LLAVE not in str(e.value)


def test_groq_sin_red_se_reintenta(requests_mock, monkeypatch, audio):
    import requests
    monkeypatch.setenv("GROQ_API_KEY", LLAVE)
    requests_mock.post(vt.GROQ_URL, exc=requests.exceptions.ConnectionError)
    with pytest.raises(vt.GroqError) as e:
        vt._transcribe_via_groq(audio)
    assert e.value.reintentable is True


def test_audio_grande_se_recomprime(monkeypatch, tmp_path):
    grande = tmp_path / "c001.mp3"
    grande.write_bytes(b"x" * 100)
    monkeypatch.setattr(vt, "GROQ_MAX_BYTES", 50)
    llamadas = []

    def falso_run(cmd, **kw):
        llamadas.append(cmd)
        (tmp_path / "c001_groq.mp3").write_bytes(b"y" * 10)

        class R:
            returncode = 0
            stderr = ""
        return R()

    import subprocess
    monkeypatch.setattr(subprocess, "run", falso_run)
    destino = vt._audio_para_groq(grande)
    assert destino.name == "c001_groq.mp3"
    assert "-ac" in llamadas[0] and "16000" in llamadas[0]
    assert vt._audio_para_groq(tmp_path / "c001_groq.mp3") == tmp_path / "c001_groq.mp3"   # chico: tal cual


def test_audio_chico_no_se_toca(audio):
    assert vt._audio_para_groq(audio) == audio


# ── transcribe_chunk con el selector ─────────────────────────────────

def test_chunk_con_groq_escribe_transcripcion_y_palabras_con_offset(requests_mock, monkeypatch, audio, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", LLAVE)
    monkeypatch.setattr(vt, "_transcribe_via_colab", lambda *a, **k: pytest.fail("no debe usar Colab"))
    requests_mock.post(vt.GROQ_URL, json=_respuesta_groq())
    chunk_dir = tmp_path / "chunks" / "c002"
    salida = vt.transcribe_chunk(audio, chunk_dir, "c002", 1260, usar_colab=True, motor="groq")
    lineas = salida.read_text(encoding="utf-8").splitlines()
    assert lineas == ["[21:00] hola gentita linda", "[21:02] cómo están"]      # sin hablantes, con offset
    palabras = json.loads((chunk_dir / "palabras.json").read_text(encoding="utf-8"))
    assert palabras[0] == {"word": "hola", "start": 1260.1, "end": 1260.4}
    assert len(palabras) == 5


def test_chunk_sin_motor_explicito_lee_el_selector(monkeypatch, audio, tmp_path, env_aislado):
    env_aislado.write_text("TRANSCRIPCION_MOTOR=groq\n", encoding="utf-8")
    usados = []
    monkeypatch.setattr(vt, "_transcribe_via_groq", lambda *a, **k: usados.append("groq") or {"segments": []})
    monkeypatch.setattr(vt, "_transcribe_via_colab", lambda *a, **k: usados.append("colab") or {"segments": []})
    vt.transcribe_chunk(audio, tmp_path / "c", "c001", 0, usar_colab=True)
    env_aislado.write_text("TRANSCRIPCION_MOTOR=colab\n", encoding="utf-8")
    vt.transcribe_chunk(audio, tmp_path / "c", "c001", 0, usar_colab=True)
    assert usados == ["groq", "colab"]


# ── CLIP-132: texto de cada línea armado con la lista de palabras ─────

def test_linea_cortada_en_la_tilde_se_arma_con_las_palabras():
    segs = [{"start": 0.0, "end": 3.0, "text": " meteme una grabaci ve"},
            {"start": 3.0, "end": 6.0, "text": " nos han llegado 1 y"}]
    pals = [{"word": w, "start": t, "end": t + 0.3} for w, t in
            [("meteme", 0.1), ("una", 0.5), ("grabación,", 0.9), ("ve.", 1.5),
             ("nos", 3.1), ("han", 3.4), ("llegado", 3.7), ("1.230", 4.2), ("y", 4.8)]]
    salida = vt._repartir_palabras(segs, pals)
    assert [s["text"] for s in salida] == ["meteme una grabación, ve.", "nos han llegado 1.230 y"]


def test_linea_sin_palabras_conserva_el_texto_de_groq():
    segs = [{"start": 0.0, "end": 2.0, "text": " hola"}, {"start": 5.0, "end": 7.0, "text": " sin palabras"}]
    salida = vt._repartir_palabras(segs, [{"word": " hola ", "start": 0.2, "end": 0.6}])
    assert [s["text"] for s in salida] == ["hola", " sin palabras"]
