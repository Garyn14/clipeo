"""CLIP-120: sesión de Claude Code del pipeline — token de larga duración, error claro sin sesión y aviso por correo
(una vez por episodio). Sin Claude real ni AWS real."""

import io
import json
import subprocess
from pathlib import Path

import pytest

import ai_client.cli_provider as cli
from ai_client import AIFatalError, alerta_sesion, perfiles
from ai_client.errors import AISinSesionError

VENCIDA = "Failed to authenticate: OAuth session expired and could not be refreshed"
OK = (0, json.dumps({"is_error": False, "result": "hola"}), "")
SIN_SESION = (1, "", VENCIDA)


class _Run:
    """Devuelve las salidas en orden (la última se repite) y guarda el entorno de cada llamada."""

    def __init__(self, salidas):
        self.salidas, self.envs = list(salidas), []

    def __call__(self, cmd, **kw):
        self.envs.append(kw.get("env") or {})
        rc, out, err = self.salidas.pop(0) if len(self.salidas) > 1 else self.salidas[0]
        return subprocess.CompletedProcess(cmd, rc, out, err)


class _Lambda:
    def __init__(self):
        self.llamadas = []

    def invoke(self, **kw):
        self.llamadas.append(json.loads(kw["Payload"]))
        return {"Payload": io.BytesIO(json.dumps({"ok": True}).encode())}


_INVOCAR_REAL = alerta_sesion._invocar


@pytest.fixture
def entorno(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("", encoding="utf-8")
    monkeypatch.setattr(perfiles, "ruta_env", lambda: env)
    monkeypatch.setattr(cli.shutil, "which", lambda _: "claude")
    for k in ("AI_CLI_PATH", "CLAUDE_CODE_OAUTH_TOKEN", "PUBLICACION_REMOTO", "AI_ALERTA_SESION",
              "AI_ALERTA_SESION_HORAS", "AI_CLI_PERFIL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("AI_ALERTA_SESION_MARCA", str(tmp_path / "marca.json"))
    lam = _Lambda()
    monkeypatch.setattr(alerta_sesion, "_invocar", lambda asunto, texto, cliente=None: _INVOCAR_REAL(asunto, texto, lam))
    return env, lam


def _llamar():
    return cli.ClaudeCliClient().messages.create(messages=[{"role": "user", "content": "x"}])


# ── Token de larga duración ──────────────────────────────────

def test_token_del_env_se_pasa_a_claude(entorno, monkeypatch):
    env, _ = entorno
    env.write_text("CLAUDE_CODE_OAUTH_TOKEN=tok-de-prueba\n", encoding="utf-8")
    run = _Run([OK])
    monkeypatch.setattr(cli.subprocess, "run", run)
    assert _llamar().content[0].text == "hola"
    assert run.envs[0]["CLAUDE_CODE_OAUTH_TOKEN"] == "tok-de-prueba"


def test_sin_token_no_se_pasa_uno_vacio(entorno, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "")
    run = _Run([OK])
    monkeypatch.setattr(cli.subprocess, "run", run)
    _llamar()
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in run.envs[0]


def test_estado_marca_token_sin_devolverlo(entorno, monkeypatch):
    env, _ = entorno
    env.write_text("CLAUDE_CODE_OAUTH_TOKEN=tok-secreto\n", encoding="utf-8")
    vistos = []

    def run(cmd, **kw):
        vistos.append(kw["env"].get("CLAUDE_CODE_OAUTH_TOKEN"))
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"loggedIn": True, "authMethod": "oauth_token"}), "")
    monkeypatch.setattr(perfiles.subprocess, "run", run)
    monkeypatch.setattr(perfiles.shutil, "which", lambda _: "claude")
    estado = perfiles.estado(None)
    assert estado["sesion"] and estado["token_larga_duracion"]
    assert vistos == ["tok-secreto"] and "tok-secreto" not in json.dumps(estado)


# ── Sin sesión: error claro, no reintentable ─────────────────

@pytest.mark.parametrize("salida", [
    SIN_SESION,
    (1, "", "Not logged in · Please run /login"),
    (1, json.dumps({"is_error": True, "api_error_status": 401, "result": "OAuth token has expired"}), ""),
])
def test_sin_sesion_es_fatal_y_explica_que_hacer(entorno, monkeypatch, salida):
    monkeypatch.setattr(cli.subprocess, "run", _Run([salida]))
    with pytest.raises(AISinSesionError) as e:
        _llamar()
    assert isinstance(e.value, AIFatalError) and not e.value.reintentable
    assert "claude setup-token" in str(e.value)


# ── Aviso por correo ─────────────────────────────────────────

def test_aviso_apagado_sin_aws(entorno, monkeypatch):
    _, lam = entorno
    monkeypatch.setattr(cli.subprocess, "run", _Run([SIN_SESION]))
    with pytest.raises(AISinSesionError):
        _llamar()
    assert lam.llamadas == []


def test_un_aviso_por_episodio_y_se_rearma_al_volver(entorno, monkeypatch):
    env, lam = entorno
    env.write_text("PUBLICACION_REMOTO=aws\n", encoding="utf-8")
    monkeypatch.setattr(cli.subprocess, "run", _Run([SIN_SESION, SIN_SESION, OK, SIN_SESION]))
    for _ in range(2):
        with pytest.raises(AISinSesionError):
            _llamar()
    assert len(lam.llamadas) == 1                         # dos fallos seguidos: un solo correo
    aviso = lam.llamadas[0]
    assert aviso["accion"] == "alerta" and aviso["asunto"].isascii()
    assert "claude auth login" in aviso["texto"] and "OAuth session expired" in aviso["texto"]
    _llamar()                                             # vuelve a funcionar: cierra el episodio
    with pytest.raises(AISinSesionError):
        _llamar()
    assert len(lam.llamadas) == 2                         # nuevo vencimiento: avisa otra vez


def test_aviso_se_repite_tras_las_horas_configuradas(entorno):
    env, lam = entorno
    env.write_text("AI_ALERTA_SESION=1\nAI_ALERTA_SESION_HORAS=6\n", encoding="utf-8")
    assert alerta_sesion.avisar("x")
    assert not alerta_sesion.avisar("x")
    Path(alerta_sesion.ruta_marca()).write_text(json.dumps({"avisado": 0}), encoding="utf-8")   # hace mucho
    assert alerta_sesion.avisar("x") and len(lam.llamadas) == 2


def test_aviso_que_falla_no_lanza_ni_marca(entorno, monkeypatch):
    env, _ = entorno
    env.write_text("AI_ALERTA_SESION=1\n", encoding="utf-8")

    def roto(*a, **k):
        raise RuntimeError("sin red")
    monkeypatch.setattr(alerta_sesion, "_invocar", roto)
    assert alerta_sesion.avisar("x") is False
    assert not Path(alerta_sesion.ruta_marca()).exists()
