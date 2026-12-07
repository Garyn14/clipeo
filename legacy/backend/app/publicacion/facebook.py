"""
facebook.py — Publicador real: Facebook Reels en la Página del cliente (Graph API, CLIP-101).

Flujo (Reels Publishing API, https://developers.facebook.com/docs/video-api/guides/reels-publishing):
  1. POST /{page_id}/video_reels upload_phase=start → video_id + upload_url. El video_id se
     guarda (on_publish_id) ANTES de subir: sin eso no se puede saber después en qué quedó.
  2. POST {upload_url} (rupload.facebook.com) con el archivo entero (headers offset / file_size).
  3. POST /{page_id}/video_reels upload_phase=finish, video_state=PUBLISHED, description.
  4. GET /{video_id}?fields=status hasta publishing_phase.status = complete (nuestro fin).
     Una fase en error → error con el motivo de Meta.

Nunca reenviar a ciegas: el contenedor (video_id) es uno solo; repetir el `finish` del mismo
video_id no crea otro Reel. Si la subida se corta, se le pregunta a Meta cuántos bytes llegaron:
completa → se sigue; incompleta → vuelve a la cola (el contenedor sin publicar no se ve). Si el
`finish` se corta, se consulta el estado antes de repetirlo.

Cuenta = una Página de Facebook (no un perfil personal). OAuth con Facebook Login: la vuelta
llega directo al backend (/publicaciones/cuentas/facebook/callback; en modo desarrollo Meta
acepta http://localhost). El token de usuario se cambia por uno de larga duración y con él se
obtiene el token de la Página, que no vence: no hay renovación (si Meta lo invalida, la cuenta
pide reconexión). Credenciales FACEBOOK_APP_ID / FACEBOOK_APP_SECRET / FACEBOOK_REDIRECT_URI
en .env (Configuración). Ningún token va a los eventos.

Facebook Login para empresas: las apps nuevas con el caso de uso de Páginas lo usan, y ahí los permisos
no van en `scope` sino en una "configuración" creada en el portal (FACEBOOK_CONFIG_ID → `config_id`).
Sin FACEBOOK_CONFIG_ID se usa el Facebook Login clásico con `scope`.
"""

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode

import requests

from app.publicacion.base import (
    DESCONOCIDO, ENTREGADO, ERROR, FALLO, NO_SUBIDO, PAUSAR, RECONECTAR, REINTENTABLE, SIN_CONFIRMAR,
    ErrorEnvio, Recuperacion, Registrar,
)

# CLIP-109: el publicador también corre en AWS Lambda (infra/aws), sin el resto del backend; por eso
# lo que solo usa el OAuth de la PC (dotenv, env_manager) se importa dentro de credenciales().

NOMBRE = "Facebook"
MENSAJE_ENTREGA = "Facebook confirmó: el Reel está publicado en la Página"

VERSION = "v23.0"
API = f"https://graph.facebook.com/{VERSION}"
URL_AUTORIZACION = f"https://www.facebook.com/{VERSION}/dialog/oauth"
SCOPES = "pages_show_list,pages_manage_posts,pages_read_engagement"
REDIRECT_DEFAULT = "http://localhost:8000/publicaciones/cuentas/facebook/callback"

DURACION_MIN_S = 3      # Reels por API: de 3 a 90 s
DURACION_MAX_S = 90
DESCRIPCION_MAX = 2200
SONDEO_INTERVALO_S = 10
SONDEO_MAX_S = 600      # ~10 min esperando que quede publicado
TIMEOUT = (15, 120)
TIMEOUT_SUBIDA = (15, 600)

_dormir = time.sleep

# error.code de la Graph API → (tipo, mensaje para el panel)
_CODIGOS = {
    190: (RECONECTAR, "El token de Facebook es inválido o venció — reconecta la Página"),
    102: (RECONECTAR, "La sesión de Facebook venció — reconecta la Página"),
    10: (RECONECTAR, "La app no tiene permiso para publicar en la Página — reconecta y acepta los permisos"),
    368: (PAUSAR, "Facebook bloqueó temporalmente las publicaciones de la Página"),
    4: (REINTENTABLE, "Facebook: demasiadas llamadas de la app"),
    17: (REINTENTABLE, "Facebook: demasiadas llamadas del usuario"),
    32: (REINTENTABLE, "Facebook: demasiadas llamadas de la Página"),
    613: (REINTENTABLE, "Facebook: demasiadas llamadas seguidas"),
    1: (REINTENTABLE, "Facebook: error temporal"),
    2: (REINTENTABLE, "Facebook: servicio no disponible por un momento"),
}


# ── Configuración ────────────────────────────────────────────

def credenciales() -> dict:
    from dotenv import dotenv_values
    from app.services.env_manager import ENV_PATH
    valores = dotenv_values(str(ENV_PATH)) if ENV_PATH.exists() else {}
    cred = {
        "app_id": (valores.get("FACEBOOK_APP_ID") or "").strip(),
        "app_secret": (valores.get("FACEBOOK_APP_SECRET") or "").strip(),
        "redirect_uri": (valores.get("FACEBOOK_REDIRECT_URI") or "").strip() or REDIRECT_DEFAULT,
        "config_id": (valores.get("FACEBOOK_CONFIG_ID") or "").strip(),
    }
    faltan = [k for k in ("app_id", "app_secret") if not cred[k]]
    if faltan:
        raise ValueError("Faltan credenciales de Facebook en Configuración: "
                         + ", ".join(f"FACEBOOK_{k.upper()}" for k in faltan))
    return cred


def duracion_s(ruta: Path) -> float | None:
    """Duración del video con ffprobe; None si no se puede saber (no bloquea el envío)."""
    if not shutil.which("ffprobe"):
        return None
    try:
        salida = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(ruta)],
            capture_output=True, text=True, timeout=30,
        ).stdout.strip()
        return float(salida)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


# ── HTTP ─────────────────────────────────────────────────────

def _error_graph(resp: requests.Response) -> dict:
    try:
        err = resp.json().get("error") or {}
    except (ValueError, AttributeError):
        return {}
    return err if isinstance(err, dict) else {"message": str(err)}


def _clasificar(resp: requests.Response, registrar: Registrar, tipo: str) -> ErrorEnvio:
    err = _error_graph(resp)
    codigo, mensaje = err.get("code"), (err.get("error_user_msg") or err.get("message") or "").strip()
    detalle = {"http": resp.status_code, "codigo": codigo, "subcodigo": err.get("error_subcode")}
    registrar("error", f"Facebook respondió {resp.status_code} (código {codigo}) en {tipo}: {mensaje}".strip(), detalle)
    clave = f"fb_{codigo}" if codigo is not None else f"http_{resp.status_code}"
    if codigo in _CODIGOS:
        t, texto = _CODIGOS[codigo]
        return ErrorEnvio(t, clave, texto, detalle)
    if isinstance(codigo, int) and 200 <= codigo < 300:   # familia de permisos
        return ErrorEnvio(RECONECTAR, clave, _CODIGOS[10][1], detalle)
    if resp.status_code == 401:
        return ErrorEnvio(RECONECTAR, clave, _CODIGOS[190][1], detalle)
    if err.get("is_transient") or resp.status_code >= 500 or resp.status_code == 429:
        return ErrorEnvio(REINTENTABLE, clave, f"Facebook no disponible (HTTP {resp.status_code})", detalle)
    return ErrorEnvio(ERROR, clave, f"Facebook rechazó el envío: {mensaje or resp.status_code}", detalle)


def _post(url: str, registrar: Registrar, tipo: str, **kwargs) -> dict:
    try:
        resp = requests.post(url, timeout=kwargs.pop("timeout", TIMEOUT), **kwargs)
    except requests.RequestException as e:
        registrar("error", f"sin conexión con Facebook ({tipo}): {type(e).__name__}", {"excepcion": str(e)[:300]})
        raise ErrorEnvio(REINTENTABLE, "red", f"Sin conexión con Facebook: {type(e).__name__}") from e
    if resp.status_code != 200:
        raise _clasificar(resp, registrar, tipo)
    try:
        return resp.json()
    except ValueError:
        return {}


def _fases(status: dict) -> dict:
    """{'subida', 'proceso', 'publicacion', 'video', 'bytes', 'error'} de status de un video."""
    status = status or {}
    error = None
    for clave in ("uploading_phase", "processing_phase", "publishing_phase"):
        fase = status.get(clave) or {}
        if fase.get("status") == "error":
            e = fase.get("errors") or fase.get("error") or {}
            if isinstance(e, list):
                e = e[0] if e else {}
            error = (e.get("message") if isinstance(e, dict) else str(e)) or f"error en {clave}"
    return {
        "subida": (status.get("uploading_phase") or {}).get("status"),
        "bytes": (status.get("uploading_phase") or {}).get("bytes_transferred"),
        "proceso": (status.get("processing_phase") or {}).get("status"),
        "publicacion": (status.get("publishing_phase") or {}).get("status"),
        "video": status.get("video_status"),
        "error": error or (status.get("video_status") == "error" and "Facebook no pudo procesar el video") or None,
    }


# ── Publicador ───────────────────────────────────────────────

class PublicadorFacebook:
    def enviar(self, ruta: Path, cuenta: dict, pub: dict, on_publish_id: Callable[[str], None],
               registrar: Registrar, on_sesion: Callable[[str], None] | None = None) -> None:
        meta = json.loads(pub["metadatos"]) if pub.get("metadatos") else {}
        descripcion = (meta.get("descripcion") or pub.get("texto") or "").strip()[:DESCRIPCION_MAX]
        pagina, token = cuenta["open_id"], cuenta["access_token"]
        if not pagina:
            raise ErrorEnvio(RECONECTAR, "sin_pagina", "La cuenta no tiene Página de Facebook — reconecta")
        dur = duracion_s(ruta)
        if dur is not None and not (DURACION_MIN_S <= dur <= DURACION_MAX_S):
            raise ErrorEnvio(ERROR, "duracion", f"Facebook Reels acepta de {DURACION_MIN_S} a {DURACION_MAX_S} s "
                                                f"por API; el clip dura {dur:.0f} s")
        size = ruta.stat().st_size

        inicio = _post(f"{API}/{pagina}/video_reels", registrar, "start",
                       data={"upload_phase": "start", "access_token": token})
        video_id, upload_url = inicio.get("video_id"), inicio.get("upload_url")
        if not video_id or not upload_url:
            registrar("error", "Facebook no devolvió el video_id / upload_url", {"http": 200})
            raise ErrorEnvio(REINTENTABLE, "respuesta_incompleta", "Facebook no devolvió dónde subir el video")
        on_publish_id(video_id)
        registrar("init", f"Facebook aceptó el envío — video {video_id} ({size} bytes)",
                  {"http": 200, "video_id": video_id, "bytes": size})

        self._subir(upload_url, ruta, size, video_id, token, registrar)
        registrar("chunk", f"video subido — id {video_id}",
                  {"http": 200, "bytes": size, "video_id": video_id, "subida_completa": True})

        self._publicar(pagina, video_id, descripcion, token, registrar)
        self._esperar_publicado(video_id, token, registrar)

    def _subir(self, upload_url: str, ruta: Path, size: int, video_id: str, token: str, registrar: Registrar) -> None:
        try:
            with open(ruta, "rb") as f:
                resp = requests.post(upload_url, data=f, timeout=TIMEOUT_SUBIDA, headers={
                    "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
                    "Content-Type": "application/octet-stream"})
        except requests.RequestException as e:
            registrar("error", f"la subida se cortó: {type(e).__name__} — consultando si llegó",
                      {"excepcion": str(e)[:300]})
            resp = None
        if resp is not None and resp.status_code == 200:
            try:
                if resp.json().get("success"):
                    return
            except ValueError:
                pass
        if resp is not None and 400 <= resp.status_code < 500 and resp.status_code not in (408, 429):
            raise _clasificar(resp, registrar, "subida")
        if resp is not None:
            registrar("error", f"la subida respondió HTTP {resp.status_code} — consultando si llegó",
                      {"http": resp.status_code})
        # Corte o respuesta rara: ¿llegaron los bytes? El contenedor sin publicar no se ve, así que
        # si la subida no se completó es seguro volver a la cola.
        try:
            f = _fases(self._status(video_id, token, registrar))
        except ErrorEnvio:
            raise ErrorEnvio(REINTENTABLE, "subida_incompleta",
                             "La subida se cortó y no se pudo consultar a Facebook — el Reel no se publicó; vuelve a la cola")
        if f["subida"] == "complete":
            return
        raise ErrorEnvio(REINTENTABLE, "subida_incompleta",
                         f"La subida no se completó ({f['bytes'] or 0} de {size} bytes) — vuelve a la cola")

    def _status(self, video_id: str, token: str, registrar: Registrar) -> dict:
        try:
            resp = requests.get(f"{API}/{video_id}", params={"fields": "status", "access_token": token},
                                timeout=TIMEOUT)
        except requests.RequestException as e:
            registrar("error", f"sin conexión con Facebook (estado): {type(e).__name__}", {"excepcion": str(e)[:300]})
            raise ErrorEnvio(REINTENTABLE, "red", f"Sin conexión con Facebook: {type(e).__name__}") from e
        if resp.status_code != 200:
            raise _clasificar(resp, registrar, "estado")
        return resp.json().get("status") or {}

    def _publicar(self, pagina: str, video_id: str, descripcion: str, token: str, registrar: Registrar) -> None:
        datos = {"upload_phase": "finish", "video_id": video_id, "video_state": "PUBLISHED",
                 "description": descripcion, "access_token": token}
        try:
            r = _post(f"{API}/{pagina}/video_reels", registrar, "finish", data=datos)
        except ErrorEnvio as e:
            if e.tipo != REINTENTABLE:
                raise
            # ¿Llegó el finish? Repetirlo sobre el mismo video_id no crea otro Reel.
            try:
                f = _fases(self._status(video_id, token, registrar))
            except ErrorEnvio:
                raise ErrorEnvio(SIN_CONFIRMAR, "sin_confirmacion",
                                 "Se subió el video pero no se pudo confirmar la publicación — "
                                 "verificá en Meta Business Suite") from e
            if f["publicacion"] not in (None, "not_started"):
                return
            r = _post(f"{API}/{pagina}/video_reels", registrar, "finish (2º intento)", data=datos)
        registrar("status", "Facebook recibió la orden de publicar el Reel",
                  {"http": 200, "success": bool(r.get("success"))})

    def _esperar_publicado(self, video_id: str, token: str, registrar: Registrar) -> None:
        ultimo = None
        for _ in range(max(1, SONDEO_MAX_S // SONDEO_INTERVALO_S)):
            try:
                f = _fases(self._status(video_id, token, registrar))
            except ErrorEnvio:
                f = None   # ya quedó registrado; seguir esperando
            if f is not None:
                resumen = (f["video"], f["proceso"], f["publicacion"])
                if resumen != ultimo:
                    registrar("status", f"Facebook: video {f['video'] or '?'} · proceso {f['proceso'] or '?'} · "
                                        f"publicación {f['publicacion'] or '?'}",
                              {"http": 200, "video": f["video"], "proceso": f["proceso"],
                               "publicacion": f["publicacion"], "error": f["error"]})
                    ultimo = resumen
                if f["error"]:
                    raise ErrorEnvio(ERROR, "rechazado", f"Facebook no publicó el Reel: {f['error']}", {"fases": f})
                if f["publicacion"] == "complete":
                    return
            _dormir(SONDEO_INTERVALO_S)
        raise ErrorEnvio(SIN_CONFIRMAR, "sin_confirmacion",
                         f"El Reel se envió pero Facebook no confirmó la publicación en {SONDEO_MAX_S // 60} min — "
                         "verificá en Meta Business Suite")

    def recuperar(self, pub: dict, cuenta: dict, registrar: Registrar) -> Recuperacion:
        video_id = pub.get("publish_id")
        if not video_id:
            return Recuperacion(NO_SUBIDO, "se interrumpió antes de que Facebook aceptara el envío (no hay video)")
        try:
            f = _fases(self._status(video_id, cuenta["access_token"], registrar))
        except ErrorEnvio as e:
            return Recuperacion(DESCONOCIDO, f"no se pudo consultar a Facebook: {e.mensaje}", e)
        registrar("status", f"Facebook tras la interrupción: subida {f['subida'] or '?'} · "
                            f"publicación {f['publicacion'] or '?'}", {"fases": f})
        if f["error"]:
            e = ErrorEnvio(ERROR, "rechazado", f"Facebook no publicó el Reel: {f['error']}")
            return Recuperacion(FALLO, e.mensaje, e)
        if f["publicacion"] == "complete":
            return Recuperacion(ENTREGADO, "Facebook confirmó tras la interrupción (publicado)")
        if f["publicacion"] in (None, "not_started"):
            return Recuperacion(NO_SUBIDO, "el Reel no llegó a publicarse (el contenedor quedó sin publicar)")
        return Recuperacion(DESCONOCIDO, f"Facebook todavía responde publicación {f['publicacion']} — "
                                         "verificá en Meta Business Suite")


# ── OAuth ────────────────────────────────────────────────────

def url_autorizacion(state: str) -> str:
    cred = credenciales()
    params = {"client_id": cred["app_id"], "redirect_uri": cred["redirect_uri"], "response_type": "code",
              "state": state}
    if cred.get("config_id"):
        params["config_id"] = cred["config_id"]   # Facebook Login para empresas: los permisos van en la configuración
    else:
        params["scope"] = SCOPES
    return URL_AUTORIZACION + "?" + urlencode(params)


def _get_token(params: dict) -> str:
    try:
        resp = requests.get(f"{API}/oauth/access_token", params=params, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise ErrorEnvio(REINTENTABLE, "red", f"Sin conexión con Facebook: {type(e).__name__}") from e
    try:
        cuerpo = resp.json()
    except ValueError:
        cuerpo = {}
    if resp.status_code != 200 or not cuerpo.get("access_token"):
        err = cuerpo.get("error") or {}
        mensaje = err.get("message") if isinstance(err, dict) else str(err)
        raise ErrorEnvio(RECONECTAR, f"http_{resp.status_code}",
                         f"Facebook rechazó el token: {mensaje or resp.status_code}", {"http": resp.status_code})
    return cuerpo["access_token"]


def canjear_codigo(code: str) -> str:
    """Token de usuario de larga duración (~60 días) a partir del code de la vuelta."""
    cred = credenciales()
    corto = _get_token({"client_id": cred["app_id"], "client_secret": cred["app_secret"],
                        "redirect_uri": cred["redirect_uri"], "code": code})
    return _get_token({"grant_type": "fb_exchange_token", "client_id": cred["app_id"],
                       "client_secret": cred["app_secret"], "fb_exchange_token": corto})


def paginas(token_usuario: str) -> list[dict]:
    """[{id, nombre, access_token}] de las Páginas donde la cuenta puede publicar. ValueError si falla."""
    try:
        resp = requests.get(f"{API}/me/accounts", timeout=TIMEOUT, params={
            "fields": "id,name,access_token,tasks", "limit": 100, "access_token": token_usuario})
        datos = resp.json().get("data") if resp.status_code == 200 else None
    except (requests.RequestException, ValueError) as e:
        raise ValueError(f"No se pudieron leer las Páginas de Facebook: {type(e).__name__}") from e
    if datos is None:
        raise ValueError(f"No se pudieron leer las Páginas de Facebook (HTTP {resp.status_code})")
    salida = [{"id": p["id"], "nombre": p.get("name") or p["id"], "access_token": p["access_token"]}
              for p in datos
              if p.get("access_token") and ("CREATE_CONTENT" in (p.get("tasks") or []) or not p.get("tasks"))]
    if not salida:
        raise ValueError("La cuenta no administra ninguna Página de Facebook donde pueda publicar — "
                         "crea la Página del cliente (o pide acceso) y vuelve a conectar")
    return salida


def tokens_de_pagina(pagina: dict) -> dict:
    """Lo que se guarda en la cuenta: el token de la Página no vence (no hay refresh)."""
    return {"open_id": pagina["id"], "access_token": pagina["access_token"],
            "access_vence": None, "refresh_token": None, "refresh_vence": None}


def necesita_renovar(cuenta: dict) -> bool:
    return False   # token de Página de larga duración: si Meta lo invalida, el envío pide reconexión


def renovar(refresh_token: str) -> dict:
    raise ValueError("Los tokens de Página de Facebook no se renuevan — reconecta la Página")
