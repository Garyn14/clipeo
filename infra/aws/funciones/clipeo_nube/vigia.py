"""
vigia.py — Lambda clipeo-vigia (CLIP-118, opción A del spike CLIP-117).

La dispara el Scheduler cada CLIPEO_VIGIA_INTERVALO (30 min por defecto). Revisa si las cuentas de directo que la PC
registró (`/clipeo/directos/objetivos`, acción "directos" de clipeo-api) están en vivo y, cuando una PASA a estar en
vivo, avisa por el tema SNS clipeo-alertas (correo al operador) para que prenda la PC.

- Un aviso por directo: el último estado conocido vive en `/clipeo/directos/estado`; solo avisa en la transición
  "no en vivo / desconocido" → "en vivo".
- No concluyente (bloqueo, error, sin respuesta) nunca cuenta como "no en vivo": se conserva el estado anterior
  (misma regla que captura/tipos_directo.py).
- Si la PC mandó su latido hace menos de CLIPEO_VIGIA_LATIDO_MIN minutos, su propio vigilante ya graba: no se avisa
  (el estado igual se actualiza, para no avisar después por un directo que ya se está grabando).
"""

import os
import time
from datetime import datetime, timedelta

from clipeo_nube import almacen as a

API_LIVE = "https://www.tiktok.com/api-live/user/room/"
PAUSA_S = 1.0   # entre consultas a TikTok, por cortesía (son pocas cuentas)


def en_vivo_tiktok(usuario: str) -> bool | None:
    """api-live de TikTok con suplantación de Chrome (sin ella responde vacío, también desde AWS: spike CLIP-117).
    2 = en vivo, 4 = sin directo; cualquier otra cosa es no concluyente."""
    try:
        from curl_cffi import requests as cffi
        resp = cffi.get(API_LIVE, impersonate="chrome", timeout=20,
                        params={"aid": "1988", "uniqueId": usuario, "sourceType": "54"})
        datos = resp.json().get("data") or {}
    except Exception:  # noqa: BLE001 — sin respuesta: no concluyente
        return None
    estado = (datos.get("liveRoom") or {}).get("status", (datos.get("user") or {}).get("status"))
    return {2: True, 4: False}.get(estado)


CHEQUEOS = {"tiktok": en_vivo_tiktok}
NOMBRES = {"tiktok": "TikTok"}


def pc_encendida(latido: str | None) -> bool:
    if not latido:
        return False
    try:
        momento = datetime.fromisoformat(latido)
    except ValueError:
        return False
    minutos = float(os.environ.get("CLIPEO_VIGIA_LATIDO_MIN", "25"))
    return a.ahora() - momento < timedelta(minutes=minutos)


def avisar(objetivo: dict) -> None:
    usuario, plataforma = objetivo["usuario"], objetivo["plataforma"]
    nombre = NOMBRES.get(plataforma, plataforma)
    intervalo = os.environ.get("CLIPEO_VIGIA_INTERVALO", "30 min")
    mensaje = (f"🔴 @{usuario} está EN VIVO en {nombre}.\n"
               f"Cliente: {objetivo.get('nicho') or '-'}\n\n"
               "Prende la PC: al arrancar el backend, el vigilante de Directos lo graba solo.\n"
               f"https://www.tiktok.com/@{usuario}/live\n\n"
               f"— clipeo-vigia (revisa cada {intervalo}; un solo aviso por directo)")
    # El asunto de SNS debe ser ASCII (sin tildes ni emojis) y de hasta 100 caracteres.
    _publicar(f"Clipeo: @{usuario} esta EN VIVO en {nombre} - prende la PC"[:100], mensaje)


def _publicar(asunto: str, texto: str) -> None:
    a.cliente("sns").publish(TopicArn=os.environ["CLIPEO_ALERTAS_ARN"], Subject=asunto, Message=texto)


def handler(evento=None, contexto=None):
    datos = a.leer_json(a.PARAM_OBJETIVOS) or {}
    objetivos = datos.get("objetivos") or []
    previo = a.leer_json(a.PARAM_ESTADO) or {}
    pc = pc_encendida(datos.get("latido"))
    nuevo, avisos, detalle = {}, [], []
    for i, o in enumerate(objetivos):
        clave = f"{o['plataforma']}:{o['usuario']}"
        chequeo = CHEQUEOS.get(o["plataforma"])
        if i and chequeo:
            time.sleep(PAUSA_S)
        vivo = chequeo(o["usuario"]) if chequeo else None
        antes = previo.get(clave)
        nuevo[clave] = antes if vivo is None else vivo
        if vivo is True and antes is not True and not pc:
            avisos.append(o)
        detalle.append({"cuenta": clave, "en_vivo": vivo})
    for o in avisos:
        avisar(o)
    if nuevo != previo:
        a.guardar_json(a.PARAM_ESTADO, nuevo)
    resultado = {"ok": True, "revisadas": len(objetivos), "pc_encendida": pc, "detalle": detalle,
                 "avisos": [f"{o['plataforma']}:{o['usuario']}" for o in avisos]}
    print(resultado)   # solo usuarios públicos y estados: sin datos sensibles
    return resultado
