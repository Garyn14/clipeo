"""
vigia.py — Lambda clipeo-vigia (CLIP-118, opción A del spike CLIP-117).

La dispara el Scheduler cada CLIPEO_VIGIA_INTERVALO (5 min por defecto). Revisa si las cuentas de directo que la PC
registró (`/clipeo/directos/objetivos`, acción "directos" de clipeo-api) están en vivo y, cuando una PASA a estar en
vivo, avisa por el tema SNS clipeo-alertas (correo al operador) para que prenda la PC.

- Un aviso por directo: el último estado conocido vive en `/clipeo/directos/estado`; solo avisa en la transición
  "no en vivo / desconocido" → "en vivo".
- No concluyente (bloqueo, error, sin respuesta) nunca cuenta como "no en vivo": se conserva el estado anterior
  (misma regla que captura/tipos_directo.py).
- Si la PC mandó su latido hace menos de CLIPEO_VIGIA_LATIDO_MIN minutos, su propio vigilante ya graba: no se avisa
  (el estado igual se actualiza, para no avisar después por un directo que ya se está grabando).
- CLIP-156: si toca grabar en la nube (modo "auto" con la PC apagada, o modo "nube"), toma el turno de la cuenta y lanza
  clipeo-grabador. Se intenta en cada vuelta mientras siga en vivo: si el grabador murió o la PC se apagó a mitad del
  directo, la vuelta siguiente lo retoma.
"""

import json
import os
import time
from datetime import datetime, timedelta

from clipeo_nube import almacen as a
from clipeo_nube import directos_nube as d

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


def avisar(objetivo: dict, grabacion: str = "no") -> None:
    """`grabacion`: "si" (la nube ya lo graba), "no" (hay que prender la PC) o el límite que lo impide."""
    usuario, plataforma = objetivo["usuario"], objetivo["plataforma"]
    nombre = NOMBRES.get(plataforma, plataforma)
    intervalo = os.environ.get("CLIPEO_VIGIA_INTERVALO", "30 min")
    prender = "Prende la PC: al arrancar el backend, el vigilante de Directos lo graba solo."
    if grabacion == "si":
        accion, asunto = "La nube ya lo está grabando: no tienes que prender la PC.", "la nube lo graba"
    elif grabacion in d.MOTIVOS_LIMITE:
        accion, asunto = f"La nube no lo graba: {d.MOTIVOS_LIMITE[grabacion]}. {prender}", "prende la PC"
    else:
        accion, asunto = prender, "prende la PC"
    mensaje = (f"🔴 @{usuario} está EN VIVO en {nombre}.\n"
               f"Cliente: {objetivo.get('nicho') or '-'}\n\n"
               f"{accion}\n"
               f"https://www.tiktok.com/@{usuario}/live\n\n"
               f"— clipeo-vigia (revisa cada {intervalo}; un solo aviso por directo)")
    # El asunto de SNS debe ser ASCII (sin tildes ni emojis) y de hasta 100 caracteres.
    _publicar(f"Clipeo: @{usuario} esta EN VIVO en {nombre} - {asunto}"[:100], mensaje)


def grabar(objetivo: dict, config: dict) -> str:
    """Lanza clipeo-grabador. Devuelve "si" (se está grabando), el límite alcanzado, o "no" si no se pudo lanzar."""
    cuenta = (objetivo["plataforma"], objetivo["usuario"])
    nicho = objetivo.get("nicho") or "sin_cliente"
    if d.turno_vigente(a.leer(d.clave_turno(*cuenta))):
        return "si"
    limite = d.limite_alcanzado(*cuenta, config)
    if limite:
        return limite
    captura = d.nombre_captura(nicho, objetivo["usuario"])
    if not d.tomar_turno(*cuenta, captura):
        return "si"   # otra vuelta se adelantó
    try:
        a.cliente("lambda").invoke(
            FunctionName=os.environ["CLIPEO_GRABADOR"], InvocationType="Event",
            Payload=json.dumps({"nicho": nicho, "plataforma": cuenta[0], "usuario": cuenta[1], "captura": captura,
                                "parte": 1}).encode())
    except Exception as e:  # noqa: BLE001 — sin grabador igual hay que avisar
        print(f"no se pudo lanzar el grabador: {type(e).__name__}")
        d.soltar_turno(*cuenta, captura)
        return "no"
    return "si"


def _publicar(asunto: str, texto: str) -> None:
    a.cliente("sns").publish(TopicArn=os.environ["CLIPEO_ALERTAS_ARN"], Subject=asunto, Message=texto)


def handler(evento=None, contexto=None):
    datos = a.leer_json(a.PARAM_OBJETIVOS) or {}
    objetivos = datos.get("objetivos") or []
    previo = a.leer_json(a.PARAM_ESTADO) or {}
    pc = pc_encendida(datos.get("latido"))
    config = d.configuracion(datos)
    nuevo, avisos, detalle = {}, [], []
    for i, o in enumerate(objetivos):
        de_la_nube = o.get("dueno") == "nube"      # CLIP-180: su cliente ya no depende de la PC
        en_nube = de_la_nube or d.debe_grabar(config["modo"], pc)
        clave = f"{o['plataforma']}:{o['usuario']}"
        chequeo = CHEQUEOS.get(o["plataforma"])
        if i and chequeo:
            time.sleep(PAUSA_S)
        vivo = chequeo(o["usuario"]) if chequeo else None
        antes = previo.get(clave)
        nuevo[clave] = antes if vivo is None else vivo
        fila = {"cuenta": clave, "en_vivo": vivo}
        if vivo is True and en_nube:
            try:
                fila["nube"] = grabar(o, config)
            except Exception as e:  # noqa: BLE001 — una cuenta con problemas no deja sin revisar a las demás
                print(f"{clave}: error al grabar {type(e).__name__}")
                fila["nube"] = "no"
        if vivo is True and antes is not True and (not pc or en_nube):
            avisos.append((o, fila.get("nube", "no")))
        detalle.append(fila)
    for o, grabacion in avisos:
        avisar(o, grabacion)
    if nuevo != previo:
        a.guardar_json(a.PARAM_ESTADO, nuevo)
    resultado = {"ok": True, "revisadas": len(objetivos), "pc_encendida": pc, "detalle": detalle,
                 "avisos": [f"{o['plataforma']}:{o['usuario']}" for o, _ in avisos]}
    print(resultado)   # solo usuarios públicos y estados: sin datos sensibles
    return resultado
