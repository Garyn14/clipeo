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

def test_sin_elegir_motor_es_groq_si_hay_llave(env_aislado):
    assert vt.motor_transcripcion() == "colab"
    env_aislado.write_text(f"GROQ_API_KEY={LLAVE}\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "groq"


def test_motor_se_relee_del_env_en_cada_llamada(env_aislado):
    env_aislado.write_text("TRANSCRIPCION_MOTOR=groq\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "groq"
    env_aislado.write_text("TRANSCRIPCION_MOTOR=Colab\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "colab"


def test_motor_invalido_cae_al_defecto(env_aislado):
    env_aislado.write_text("TRANSCRIPCION_MOTOR=whisper\n", encoding="utf-8")
    assert vt.motor_transcripcion() == "colab"


def test_estado_transcripcion_groq_con_llave_no_toca_colab(env_aislado, monkeypatch):
    monkeypatch.setattr(vt, "colab_vivo", lambda timeout=10.0: pytest.fail("no debe tocar Colab"))
    env_aislado.write_text(f"TRANSCRIPCION_MOTOR=groq\nGROQ_API_KEY={LLAVE}\n", encoding="utf-8")
    assert vt.estado_transcripcion() == {"motor": "groq", "vivo": True, "motivo": "", "respaldo": None}


@pytest.mark.parametrize("env, colab, esperado", [
    ("TRANSCRIPCION_MOTOR=colab\n", (False, "túnel caído"), ("colab", False, "túnel caído", None)),
    (f"TRANSCRIPCION_MOTOR=colab\nGROQ_API_KEY={LLAVE}\n", (False, "túnel caído"), ("colab", True, "túnel caído", "groq")),
    ("TRANSCRIPCION_MOTOR=groq\n", (True, ""), ("groq", True, "falta GROQ_API_KEY en .env (Configuración → Transcripción)", "colab")),
    ("TRANSCRIPCION_MOTOR=colab\n", (True, ""), ("colab", True, "", None)),
])
def test_estado_transcripcion_dice_el_respaldo(env_aislado, monkeypatch, env, colab, esperado):
    monkeypatch.setattr(vt, "colab_vivo", lambda timeout=10.0: colab)
    env_aislado.write_text(env, encoding="utf-8")
    assert tuple(vt.estado_transcripcion().values()) == esperado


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
    salida, nota = vt.transcribe_chunk(audio, chunk_dir, "c002", 1260, motor="groq")
    assert nota == "Groq combinado"
    lineas = salida.read_text(encoding="utf-8").splitlines()
    assert lineas == ["[21:00] hola gentita linda", "[21:02] cómo están"]      # sin hablantes, con offset
    palabras = json.loads((chunk_dir / "palabras.json").read_text(encoding="utf-8"))
    assert palabras[0] == {"word": "hola", "start": 1260.1, "end": 1260.4}
    assert len(palabras) == 5


def test_chunk_corrige_los_nombres_en_texto_y_palabras(monkeypatch, audio, tmp_path):
    seg = {"start": 0.0, "end": 2.0, "text": "¡jorjito, ven!",
           "words": [{"word": "¡jorjito,", "start": 0.1, "end": 0.5}, {"word": "ven!", "start": 0.6, "end": 0.9}]}
    monkeypatch.setattr(vt, "_transcribe_via_groq", lambda *a, **k: {"segments": [seg], "language": "es"})
    salida, _ = vt.transcribe_chunk(audio, tmp_path / "c", "c001", 0, motor="groq", nombres=[{"nombre": "Jorgito"}])
    assert salida.read_text(encoding="utf-8") == "[00:00] ¡Jorgito, ven!\n"
    assert json.loads((tmp_path / "c" / "palabras.json").read_text(encoding="utf-8"))[0]["word"] == "¡Jorgito,"


# ── CLIP-163: combinar los dos modelos y respaldo en la nube ──────────

def _seg(inicio, texto):
    pal = texto.split()
    return {"start": inicio, "end": inicio + 0.4 * len(pal), "text": texto,
            "words": [{"word": w, "start": inicio + 0.4 * i, "end": inicio + 0.4 * i + 0.3} for i, w in enumerate(pal)]}


def test_combinar_rellena_solo_lo_que_se_salto_el_principal():
    principal = [_seg(0.0, "hola gentita linda cómo están hoy todos"), _seg(24.0, "vamos a la tienda ahora mismo pues")]
    apoyo = [_seg(0.0, "hola gente linda como estan hoy todos"),
             _seg(12.0, "permiso yo permiso a Dios compadre dice él"), _seg(24.0, "vamos a la tienda ahora mismo pues")]
    salida, segundos = vt.combinar_segmentos(principal, apoyo)
    assert [s["text"] for s in salida] == ["hola gentita linda cómo están hoy todos",
                                           "permiso yo permiso a Dios compadre dice él",
                                           "vamos a la tienda ahora mismo pues"]
    assert segundos > 0


def test_combinar_no_copia_bucles_ni_ruido_suelto():
    principal = [_seg(0.0, "hola a todos")]
    assert vt.combinar_segmentos(principal, [_seg(12.0, "ya ya ya ya ya ya ya ya")]) == (principal, 0)
    assert vt.combinar_segmentos(principal, [_seg(12.0, "gracias por ver")]) == (principal, 0)
    assert vt.combinar_segmentos(principal, []) == (principal, 0)


def _motores(monkeypatch, groq, colab, colab_listo=True, llave=True):
    """groq: dict modelo → resultado o lista de resultados; un GroqError se lanza."""
    monkeypatch.setattr(vt, "groq_configurado", lambda: (llave, "" if llave else "sin llave"))
    monkeypatch.setattr(vt, "colab_vivo", lambda timeout=10.0: (colab_listo, "" if colab_listo else "apagado"))
    pedidos = []

    def falso_groq(audio, language="es", timeout=600, modelo=None):
        pedidos.append(modelo)
        r = groq[modelo]
        r = r.pop(0) if isinstance(r, list) else r
        if isinstance(r, Exception):
            raise r
        return {"segments": [_seg(0.0, r)], "language": "es"}

    def falso_colab(audio, language="es"):
        pedidos.append("colab")
        if isinstance(colab, Exception):
            raise colab
        return {"segments": [_seg(0.0, colab)], "language": "es"}

    monkeypatch.setattr(vt, "_transcribe_via_groq", falso_groq)
    monkeypatch.setattr(vt, "_transcribe_via_colab", falso_colab)
    return pedidos


V3, TURBO = vt.GROQ_MODELO_DEFECTO, vt.GROQ_MODELO_APOYO


def test_si_un_modelo_de_groq_falla_sale_con_el_otro(monkeypatch, audio):
    pedidos = _motores(monkeypatch, {V3: vt.GroqError("cupo", espera_s=60), TURBO: "hola turbo"}, "no")
    data = vt.transcribir_remoto(audio, "groq")
    assert data["segments"][0]["text"] == "hola turbo" and TURBO in data["nota"]
    assert "colab" not in pedidos


def test_si_groq_falla_entero_entra_colab_y_queda_en_la_nota(monkeypatch, audio):
    mala = vt.GroqError("llave rechazada", reintentable=False)
    _motores(monkeypatch, {V3: mala, TURBO: mala}, "hola colab")
    data = vt.transcribir_remoto(audio, "groq")
    assert data["motor"] == "colab" and "respaldo: llave rechazada" in data["nota"]


def test_si_colab_esta_apagado_entra_groq_sin_mandarle_el_audio(monkeypatch, audio):
    pedidos = _motores(monkeypatch, {V3: "hola", TURBO: "hola"}, "no", colab_listo=False)
    data = vt.transcribir_remoto(audio, "colab")
    assert data["motor"] == "groq" and "apagado" in data["nota"] and pedidos == [V3, TURBO]


def test_sin_cupo_ni_colab_espera_lo_menor_y_vuelve_a_probar(monkeypatch, audio):
    _motores(monkeypatch, {V3: [vt.GroqError("cupo", espera_s=900), "ya"],
                           TURBO: [vt.GroqError("cupo", espera_s=300), "ya"]}, "no", colab_listo=False)
    dormidas = []
    data = vt.transcribir_remoto(audio, "groq", dormir=dormidas.append)
    assert dormidas == [300] and data["motor"] == "groq"


def test_la_espera_tiene_tope(monkeypatch, audio):
    cupo = vt.GroqError("cupo", espera_s=3600)
    _motores(monkeypatch, {V3: cupo, TURBO: cupo}, "no", colab_listo=False)
    dormidas = []
    with pytest.raises(vt.GroqError, match="más tarde") as e:
        vt.transcribir_remoto(audio, "groq", dormir=dormidas.append)
    assert dormidas == [3600, 3600] and e.value.reintentable is False


@pytest.mark.parametrize("error, colab_listo, reintentable", [
    (vt.GroqError("sin red"), False, True),
    (vt.GroqError("sin llave", reintentable=False), False, True),   # el túnel puede volver: pasos.py reintenta
])
def test_sin_ningun_motor_falla_sin_usar_la_pc(monkeypatch, audio, error, colab_listo, reintentable):
    _motores(monkeypatch, {V3: error, TURBO: error}, "no", colab_listo=colab_listo)
    with pytest.raises(vt.GroqError, match="Ningún motor") as e:
        vt.transcribir_remoto(audio, "groq", dormir=lambda s: pytest.fail("no debe esperar"))
    assert e.value.reintentable is reintentable


def test_colab_sin_llave_de_groq_no_intenta_groq(monkeypatch, audio):
    pedidos = _motores(monkeypatch, {}, vt.ColabError("murió el job"), llave=False)
    with pytest.raises(vt.ColabError, match="murió el job"):
        vt.transcribir_remoto(audio, "colab")
    assert pedidos == ["colab"]


def test_la_pc_nunca_transcribe():
    """Decisión del operador (CLIP-163): el piloto no puede cargar un modelo de voz local."""
    from pathlib import Path
    raiz = Path(vt.__file__).resolve().parents[1]
    for f in [raiz / "pipeline.py", *(raiz / "transcripcion").glob("*.py")]:
        texto = f.read_text(encoding="utf-8")
        assert "import whisperx" not in texto and "faster_whisper" not in texto, f.name


def test_429_guarda_la_espera_que_pide_groq(requests_mock, monkeypatch, audio):
    monkeypatch.setenv("GROQ_API_KEY", LLAVE)
    requests_mock.post(vt.GROQ_URL, status_code=429, headers={"retry-after": "840"},
                       json={"error": {"message": "seconds of audio per hour (ASPH)"}})
    with pytest.raises(vt.GroqError) as e:
        vt._transcribe_via_groq(audio)
    assert e.value.espera_s == 840


# ── CLIP-163: nombres corregidos por sonido ───────────────────────────

NOMBRES = [{"nombre": "Jorgito"}, {"nombre": "Matiwasi"}, {"nombre": "Yolu", "oidos": ["yolo"], "tras": ["tío", "tía"]}]


@pytest.mark.parametrize("texto, esperado", [
    ("dime jorjito, corjito o Jorito", "dime Jorgito, Jorgito o Jorgito"),
    ("la canción de matiwazi y Matiguasi", "la canción de Matiwasi y Matiwasi"),
    ("el tío Yolo dijo yolo", "el tío Yolu dijo yolo"),
    ("Jorge y Matías compran un gorrito", "Jorge y Matías compran un gorrito"),
    ("ya está bien escrito Jorgito", "ya está bien escrito Jorgito"),
])
def test_nombres_por_sonido(texto, esperado):
    from transcripcion.transcript_cleaner import corregir_nombres
    segs, _ = corregir_nombres([{"text": texto, "words": []}], NOMBRES)
    assert segs[0]["text"] == esperado


def test_tio_y_yolo_en_segmentos_seguidos():
    from transcripcion.transcript_cleaner import corregir_nombres
    segs, cuenta = corregir_nombres([{"text": "dice el tío"}, {"text": "Yolo, pues"}], NOMBRES)
    assert segs[1]["text"] == "Yolu, pues" and cuenta == {"Yolo → Yolu": 1}


@pytest.mark.parametrize("nicho", ["tio_yolu", "zapatillas_peru"])
def test_los_nichos_traen_sus_nombres(nicho):
    from pathlib import Path
    from contexto.context_loader import ContextLoader
    config = ContextLoader(contexto_dir=str(Path(vt.__file__).resolve().parents[1] / "contexto")).load_nicho(nicho)
    assert "Jorgito" in [n["nombre"] for n in config["nombres_transcripcion"]]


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
