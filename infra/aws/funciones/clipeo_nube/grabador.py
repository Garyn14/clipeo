"""
grabador.py — Lambda clipeo-grabador (CLIP-156): graba un directo de TikTok cuando la PC está apagada.

La lanza clipeo-vigia con {nicho, plataforma, usuario, captura, parte: 1}. Copia el FLV del directo tal cual (sin
ffmpeg) y lo guarda en S3 en pedazos de hasta 2 min: si la función muere, se pierde como mucho el último pedazo.

Una Lambda dura 15 min como máximo: antes de acabar lanza la parte siguiente y sigue unos segundos más, así las dos se
solapan y la PC las une sin huecos. Termina cuando acaba el directo, se llega a un límite, el operador pasa a "Solo PC"
o pierde el turno de la cuenta. Nunca se registran las URL del video (van firmadas).
"""

import json
import os
import time
import urllib.request

from clipeo_nube import almacen as a
from clipeo_nube import directos_nube as d

API_LIVE = "https://www.tiktok.com/api-live/user/room/"
SOLAPE_S = 12            # lo que sigue grabando después de lanzar la parte siguiente
MARGEN_FIN_S = 45        # reserva para guardar el último pedazo y el estado
PEDAZO_S = 120
PEDAZO_BYTES = 16 * 1024 * 1024
LATIDO_S = 60            # renovar el turno y mirar límites y modo
ESPERAS_S = (3, 10, 20, 30)   # reintentos cuando el video se corta y no se sabe si el directo sigue
BITRATE_MAX = 2_500_000  # como mucho ~1,1 GB por hora: la descarga a la PC tiene capa gratuita
PARTES_MAX = 60          # freno ante una cadena sin fin (~14 h)


def consultar_sala(usuario: str) -> tuple[int | None, dict]:
    """(estado, calidades): 2 = en vivo, 4 = terminó, None = no concluyente."""
    try:
        from curl_cffi import requests as cffi
        sala = (cffi.get(API_LIVE, impersonate="chrome", timeout=20, params={
            "aid": "1988", "uniqueId": usuario, "sourceType": "54"}).json().get("data") or {})
        vivo = sala.get("liveRoom") or {}
        estado = vivo.get("status", (sala.get("user") or {}).get("status"))
        crudo = ((vivo.get("streamData") or {}).get("pull_data") or {}).get("stream_data")
        return (estado if estado in (2, 4) else None), (json.loads(crudo) if crudo else {}).get("data") or {}
    except Exception:  # noqa: BLE001 — sin respuesta: no concluyente
        return None, {}


def elegir_url(calidades: dict) -> str | None:
    """El video H.264 de mayor bitrate que no pase de BITRATE_MAX; si todos pasan, el menor. Sin audio solo."""
    opciones = []
    for nombre, q in calidades.items():
        principal = (q or {}).get("main") or {}
        url = principal.get("flv")
        if nombre == "ao" or not str(url or "").startswith(("https://", "http://")):
            continue
        try:
            info = json.loads(principal.get("sdk_params") or "{}")
        except ValueError:
            info = {}
        codec = str(info.get("VCodec") or "h264").lower()
        opciones.append((codec in ("h264", "avc"), int(info.get("vbitrate") or 0), url))
    if not opciones:
        return None
    mejores = [o for o in opciones if o[0]] or opciones
    caben = [o for o in mejores if o[1] <= BITRATE_MAX]
    return (max(caben, key=lambda o: o[1]) if caben else min(mejores, key=lambda o: o[1]))[2]


def abrir(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20)


def lanzar_parte(evento: dict) -> None:
    a.cliente("lambda").invoke(FunctionName=os.environ["CLIPEO_GRABADOR"], InvocationType="Event",
                               Payload=json.dumps(evento).encode())


class Parte:
    def __init__(self, evento: dict, fin: float, reloj=time.monotonic, dormir=time.sleep):
        self.ev, self.fin, self.reloj, self.dormir = evento, fin, reloj, dormir
        self.cuenta = (evento["plataforma"], evento["usuario"])
        self.captura, self.parte = evento["captura"], int(evento.get("parte") or 1)
        self.toma, self.relevo, self.bytes, self.motivo = 0, False, 0, None
        self.contado = self.ultimo_latido = reloj()
        self.pendientes = 0
        self.config = d.leer_configuracion()

    def latido(self) -> str | None:
        """Suma el consumo, renueva el turno y dice si hay que parar (motivo) o seguir (None)."""
        ahora = self.reloj()
        self.ultimo_latido = ahora
        segundos, self.contado = int(ahora - self.contado), ahora
        d.sumar_consumo(*self.cuenta, segundos, self.pendientes)
        self.pendientes = 0
        if not d.renovar_turno(*self.cuenta, self.captura):
            return "turno"
        self.config = d.leer_configuracion()
        if self.config["modo"] == "pc":
            return "modo"
        return d.limite_alcanzado(*self.cuenta, self.config)

    def _relevar(self) -> None:
        """Cerca del final lanza la parte siguiente. Desde ahí esta solo hace el solape: no cuenta consumo ni turno."""
        if self.relevo or self.parte >= PARTES_MAX or self.reloj() < self.fin - SOLAPE_S:
            return
        self.motivo = self.latido()
        if not self.motivo:
            lanzar_parte({**self.ev, "parte": self.parte + 1})
            self.relevo = True

    def grabar_toma(self, url: str) -> str:
        """Copia una conexión hasta que se corte ("corte"), toque el relevo ("relevo") o haya que parar (motivo)."""
        self.toma += 1
        self.motivo = None
        pedazo, n, desde = bytearray(), 0, self.reloj()

        def guardar():
            nonlocal pedazo, n, desde
            if pedazo:
                n += 1
                d.guardar_pedazo(self.captura, self.parte, self.toma, n, bytes(pedazo))
                self.bytes += len(pedazo)
            pedazo, desde = bytearray(), self.reloj()
        try:
            with abrir(url) as flujo:
                while True:
                    bloque = flujo.read1(65536)
                    if not bloque:
                        return "corte"
                    pedazo += bloque
                    self.pendientes += len(bloque)
                    ahora = self.reloj()
                    if len(pedazo) >= PEDAZO_BYTES or ahora - desde >= PEDAZO_S:
                        guardar()
                    if ahora >= self.fin:
                        return "relevo"
                    self._relevar()
                    if not self.motivo and not self.relevo and ahora - self.ultimo_latido >= LATIDO_S:
                        self.motivo = self.latido()
                    if self.motivo:
                        return self.motivo
        except OSError:   # corte de red o sin datos (URLError y TimeoutError son OSError)
            return "corte"
        finally:
            guardar()

    def correr(self) -> str:
        """Graba hasta el final de la parte. Devuelve por qué paró; "relevo" si sigue otra parte."""
        motivo = self.latido()
        if motivo:
            return motivo
        fallos = 0
        while True:
            estado, calidades = consultar_sala(self.ev["usuario"])
            if estado == 4:
                return "relevo" if self.relevo else "fin"   # con relevo, la otra parte cierra la captura
            url = elegir_url(calidades) if estado == 2 else None
            if url:
                antes = self.bytes
                motivo = self.grabar_toma(url)
                if motivo != "corte":
                    return motivo
                if self.bytes > antes:
                    fallos = 0
            if self.relevo:
                return "relevo"
            if fallos >= len(ESPERAS_S):
                return "sin_respuesta"
            self.dormir(ESPERAS_S[fallos])
            fallos += 1
            motivo = self.latido()
            if motivo:
                return motivo


TEXTOS = {"fin": ("terminado", "el directo terminó"),
          "modo": ("terminado", "pasaste la grabación a «Solo PC»"),
          "sin_respuesta": ("error", "el video se cortó y TikTok no respondió"),
          "relevo": ("error", "se llegó al máximo de partes")}


def handler(evento, contexto=None):
    restante = contexto.get_remaining_time_in_millis() / 1000 if contexto else 900
    captura = d.validar_captura(evento["captura"])
    parte = Parte(evento, time.monotonic() + restante - MARGEN_FIN_S)
    if parte.parte == 1:
        d.guardar_estado(captura, {"nicho": evento["nicho"], "plataforma": evento["plataforma"],
                                   "usuario": evento["usuario"], "estado": "grabando", "motivo": "",
                                   "inicio": a.iso(a.ahora()), "fin": None})
    motivo = parte.correr()
    if not parte.relevo and motivo != "turno":   # con relevo cierra la otra parte; sin turno, ya no es suya
        cerrar(parte, motivo)
    resultado = {"captura": captura, "parte": parte.parte, "tomas": parte.toma, "bytes": parte.bytes, "motivo": motivo}
    print(resultado)
    return resultado


def cerrar(parte: Parte, motivo: str) -> None:
    d.sumar_consumo(*parte.cuenta, int(parte.reloj() - parte.contado), parte.pendientes)
    estado, texto = TEXTOS.get(motivo) or ("terminado", d.MOTIVOS_LIMITE[motivo])
    datos = {**(d.leer_estado(parte.captura) or {}), "estado": estado, "motivo": texto, "fin": a.iso(a.ahora())}
    d.guardar_estado(parte.captura, datos)
    d.soltar_turno(*parte.cuenta, parte.captura)
    usado = d.consumo([{"plataforma": parte.cuenta[0], "usuario": parte.cuenta[1]}])
    cuenta = usado["cuentas"][":".join(parte.cuenta)]
    c, usuario = parte.config, parte.ev["usuario"]
    a.avisar(f"Clipeo: termino la grabacion en la nube de @{usuario}",
             f"@{usuario} ({parte.ev['nicho']}): {texto}.\n\n"
             f"Hoy: {cuenta['dia_h']:.1f} de {c['dia_h']:g} h · Este mes: {cuenta['mes_h']:.1f} de {c['mes_h']:g} h · "
             f"Todos los clientes: {usado['total_h']:.1f} de {c['total_h']:g} h.\n\n"
             "Cuando prendas la PC, el directo se descarga solo y aparece en Directos. Los videos se borran de la nube "
             "a los 30 días.\n\n— clipeo-grabador")
