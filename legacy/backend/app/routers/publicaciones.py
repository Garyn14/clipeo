import json
import os
import secrets
import threading
from datetime import datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app.publicacion import cola, cuentas, db, delegada, facebook, horarios, motor, tiktok, youtube
from app.publicacion.base import ErrorEnvio
from app.publicacion.db import PLATAFORMAS
from app.services import revision_cola
from investigacion.negocio import clientes, nombre_cliente

router = APIRouter(prefix="/publicaciones", tags=["publicaciones"])

ESTADO_OAUTH_VIGENCIA = timedelta(minutes=30)


class PrioridadBody(BaseModel):
    activa: bool


class MoverBody(BaseModel):
    direccion: str            # "arriba" | "abajo"


class NichoBody(BaseModel):
    nicho: str
    plataforma: str = "tiktok"


class ConectarTikTokBody(BaseModel):
    nicho: str
    url_pegada: str


class ElegirPaginaBody(BaseModel):
    clave: str
    pagina_id: str


class HorariosBody(BaseModel):
    horarios: str             # "8,12,16,20"


class TopeBody(BaseModel):
    max_por_dia: int | None = None   # CLIP-102: None = sin tope


class EjecucionBody(BaseModel):
    ejecucion: str            # CLIP-108: "local" | "remoto"


def _publica(pub: dict) -> dict:
    """La publicación tal como la ve el panel: sin la URL de la sesión de subida (sirve para subir)."""
    return {k: v for k, v in pub.items() if k != "sesion_subida"}


def _con_eventos(conn, pub: dict) -> dict:
    return {**_publica(pub), "eventos": cola.eventos(conn, pub["id"])}


def _plataforma_valida(plataforma: str) -> str:
    if plataforma not in PLATAFORMAS:
        raise HTTPException(400, f"Plataforma desconocida: {plataforma}")
    return plataforma


def _estimaciones(conn, plataforma: str, nicho: str, cuenta: dict | None, momento: datetime) -> dict:
    """
    Cuándo sale cada clip de la cola, con las mismas reglas del motor (horarios.estimar):
      por_pub:        {pub_id: {"sale", "horario"}}
      motivo:         por qué no se puede estimar (sin cuenta / reconectar), o None
      siguiente_libre: si la cola está vacía, cuándo saldría un clip aprobado ahora
    """
    vacio = {"por_pub": {}, "motivo": None, "siguiente_libre": None}
    if cuenta is None:
        return {**vacio, "motivo": "sin cuenta conectada: los clips esperan en la cola"}
    if cuenta["estado"] == "requiere_reconexion":
        return {**vacio, "motivo": "hay que reconectar la cuenta para que se envíe algo"}
    if cuenta.get("ejecucion") == "remoto":   # CLIP-108: lo encargado sale a su hora; lo demás, estimado
        plan = delegada.plan(conn, cuenta, momento)
        return {**vacio, "por_pub": {i["pub"]["id"]: {
            "sale": horarios.iso(i["sale"]),
            "horario": i["pub"]["slot"] if i["firme"] else horarios.iso(i["slot"])} for i in plan}}
    en_cola = cola.listar(conn, nicho, "en_cola", plataforma=plataforma)
    pausa = (datetime.fromisoformat(cuenta["pausada_hasta"])
             if cuenta["estado"] == "pausada" and cuenta["pausada_hasta"] else None)
    salidas = horarios.estimar(momento, cuenta["horarios"], cola.slots_ocupados(conn, nicho, plataforma),
                               cola.ultimo_envio(conn, nicho, plataforma), max(len(en_cola), 1), pausa,
                               cuenta.get("max_por_dia"), cola.envios_por_dia(conn, nicho, plataforma))
    if not en_cola:
        return {**vacio, "siguiente_libre": horarios.iso(salidas[0][0]) if salidas else None}
    return {**vacio, "por_pub": {
        p["id"]: {"sale": horarios.iso(sale), "horario": horarios.iso(slot)}
        for p, (sale, slot) in zip(en_cola, salidas)
    }}


_DONDE_VERIFICAR = {"tiktok": "verificá la bandeja en la app", "youtube": "verificá en YouTube Studio",
                    "facebook": "verificá en Meta Business Suite"}


def _alertas(plataforma: str, cuenta: dict | None, conteos: dict[str, int], dias_cola: float | None) -> list[dict]:
    alertas = []
    if cuenta is None:
        if conteos.get("en_cola"):
            alertas.append({"nivel": "warn", "texto": "Sin cuenta conectada: los clips esperan en la cola"})
    elif cuenta["estado"] == "requiere_reconexion":
        alertas.append({"nivel": "error", "texto": f"Hay que reconectar la cuenta: {cuenta['motivo']}"})
    elif cuenta["estado"] == "pausada":
        alertas.append({"nivel": "warn",
                        "texto": f"Cuenta pausada hasta {cuenta['pausada_hasta']}: {cuenta['motivo']}"})
    if conteos.get("error"):
        alertas.append({"nivel": "error", "texto": f"{conteos['error']} envío(s) con error sin resolver"})
    if conteos.get("sin_confirmar"):
        alertas.append({"nivel": "error",
                        "texto": f"{conteos['sin_confirmar']} envío(s) sin confirmar: {_DONDE_VERIFICAR[plataforma]}"})
    if cuenta and cuenta.get("ejecucion") == "remoto" and delegada.salud_remota.get("dlq"):
        alertas.append({"nivel": "error",
                        "texto": f"El servicio remoto no pudo disparar {delegada.salud_remota['dlq']} publicación(es): "
                                 "revisar la cola clipeo-dlq en AWS (infra/aws/README.md)"})
    if cuenta and dias_cola is not None and dias_cola < 1:
        alertas.append({"nivel": "warn", "texto": "Queda menos de un día de clips en la cola"})
    return alertas


@router.get("/resumen")
def resumen():
    conn = db.conectar()
    try:
        momento = horarios.ahora()
        lista_cuentas = {(c["plataforma"], c["nicho"]): c for c in cuentas.listar(conn)}
        claves = set(lista_cuentas) | {
            (f["plataforma"], f["nicho"])
            for f in conn.execute("SELECT DISTINCT plataforma, nicho FROM publicaciones").fetchall()
        }
        salida = []
        # orden: por plataforma (como PLATAFORMAS) y nicho
        for plataforma, nicho in sorted(claves, key=lambda k: (PLATAFORMAS.index(k[0]) if k[0] in PLATAFORMAS else 99, k[1])):
            cuenta = lista_cuentas.get((plataforma, nicho))
            conteos = {f["estado"]: f["n"] for f in conn.execute(
                "SELECT estado, COUNT(*) AS n FROM publicaciones WHERE plataforma = ? AND nicho = ? GROUP BY estado",
                (plataforma, nicho))}
            horas = horarios.parsear_horarios(cuenta["horarios"]) if cuenta else None
            en_espera = conteos.get("en_cola", 0) + conteos.get("encargada", 0)   # CLIP-108
            dias_cola = horarios.dias_de_cola(en_espera, horas, cuenta["max_por_dia"] if cuenta else None)   # CLIP-114
            ultima = conn.execute("SELECT * FROM revisiones WHERE plataforma = ? AND nicho = ? ORDER BY id DESC LIMIT 1",
                                  (plataforma, nicho)).fetchone()
            est = _estimaciones(conn, plataforma, nicho, cuenta, momento)
            fila = cola.en_fila(conn, nicho, plataforma)
            primero = min(fila, key=lambda p: est["por_pub"].get(p["id"], {}).get("sale") or "~") if fila else None
            proximo = None
            if primero and primero["id"] in est["por_pub"]:
                proximo = {**est["por_pub"][primero["id"]], "id": primero["id"],
                           "clip_id": primero["clip_id"], "titulo": primero["titulo"]}
            salida.append({
                "plataforma": plataforma,
                "nicho": nicho,
                "cliente": nombre_cliente(nicho),   # CLIP-85: nombre visible del cliente
                "cuenta": cuentas.publica(cuenta) if cuenta else None,
                "proximo_envio": proximo,
                "proximo_envio_motivo": est["motivo"],
                "siguiente_libre": est["siguiente_libre"],
                "proximo_horario": horarios.iso(horarios.proximo_slot(momento, horas)) if horas else None,
                "conteos": conteos,
                "dias_cola": dias_cola,
                "ultima_revision": dict(ultima) if ultima else None,
                "alertas": _alertas(plataforma, cuenta, conteos, dias_cola),
            })
        return {"ahora": horarios.iso(momento), "intervalo_s": motor.INTERVALO_S, "nichos": salida}
    finally:
        conn.close()


@router.get("")
def listar(nicho: str | None = None, estado: str | None = None, plataforma: str = "tiktok"):
    """Las publicaciones en cola traen sale_aprox / horario_estimado (ver _estimaciones)."""
    _plataforma_valida(plataforma)
    conn = db.conectar()
    try:
        pubs = cola.listar(conn, nicho, estado, plataforma=plataforma)
        momento = horarios.ahora()
        estimado: dict[int, dict] = {}
        for n in {p["nicho"] for p in pubs if p["estado"] in cola.EN_FILA}:
            estimado.update(_estimaciones(conn, plataforma, n, cuentas.por_nicho(conn, n, plataforma),
                                          momento)["por_pub"])
        return [{**_publica(p), "sale_aprox": estimado.get(p["id"], {}).get("sale"),
                 "horario_estimado": estimado.get(p["id"], {}).get("horario")} for p in pubs]
    finally:
        conn.close()


@router.get("/revisiones")
def revisiones(nicho: str | None = None, plataforma: str = "tiktok", limite: int = 30):
    conn = db.conectar()
    try:
        sql, args = "SELECT * FROM revisiones WHERE plataforma = ?", [plataforma]
        if nicho:
            sql += " AND nicho = ?"
            args.append(nicho)
        sql += " ORDER BY id DESC LIMIT ?"
        return [dict(f) for f in conn.execute(sql, (*args, limite)).fetchall()]
    finally:
        conn.close()


@router.get("/temas/{nicho}")
def temas(nicho: str):
    """CLIP-160: la última revisión diaria de la cola del cliente (qué adelantó y por qué)."""
    if nicho not in clientes():
        raise HTTPException(404, "Cliente no encontrado")
    return revision_cola.estado(nicho)


@router.post("/temas/{nicho}/revisar")
def revisar_temas(nicho: str):
    if nicho not in clientes():
        raise HTTPException(404, "Cliente no encontrado")
    if not revision_cola.revisar_en_fondo(nicho):
        raise HTTPException(409, "Ya se está revisando la cola de este cliente")
    return revision_cola.estado(nicho)


@router.get("/{pub_id}")
def detalle(pub_id: int):
    conn = db.conectar()
    try:
        return _con_eventos(conn, cola.obtener(conn, pub_id))
    except cola.PublicacionNoEncontrada:
        raise HTTPException(404, "Publicación no encontrada")
    finally:
        conn.close()


def _accion(fn, pub_id: int, *args):
    conn = db.conectar()
    try:
        pub = _con_eventos(conn, fn(conn, pub_id, *args))
        if pub.get("remoto_pendiente"):   # CLIP-108: reflejar en el remoto ya (cancelar o reprogramar)
            motor.sincronizar_en_fondo()
        return pub
    except cola.PublicacionNoEncontrada:
        raise HTTPException(404, "Publicación no encontrada")
    except (cola.TransicionInvalida, ValueError) as e:
        raise HTTPException(409, str(e))
    finally:
        conn.close()


@router.post("/{pub_id}/mover")
def mover(pub_id: int, body: MoverBody):
    return _accion(cola.mover, pub_id, body.direccion)


@router.post("/{pub_id}/prioridad")
def prioridad(pub_id: int, body: PrioridadBody):
    """CLIP-127: el clip va primero (o vuelve a su lugar) en las colas de todas las plataformas donde espera."""
    conn = db.conectar()
    try:
        pub = cola.obtener(conn, pub_id)
        if pub["estado"] not in cola.EN_FILA:
            raise HTTPException(409, "Solo se cambia la prioridad de lo que está en cola")
        cambiadas = cola.priorizar_clip(conn, pub["session_id"], pub["clip_id"], body.activa)
        if any(p["remoto_pendiente"] for p in cambiadas):
            motor.sincronizar_en_fondo()
        return _con_eventos(conn, cola.obtener(conn, pub_id))
    except cola.PublicacionNoEncontrada:
        raise HTTPException(404, "Publicación no encontrada")
    finally:
        conn.close()


@router.post("/{pub_id}/quitar")
def quitar(pub_id: int):
    return _accion(cola.quitar, pub_id)


@router.post("/{pub_id}/reintentar")
def reintentar(pub_id: int):
    return _accion(cola.reintentar, pub_id)


@router.post("/{pub_id}/marcar-recibido")
def marcar_recibido(pub_id: int):
    return _accion(cola.marcar_recibido, pub_id)


@router.post("/acciones/revisar-ahora")
def revisar_ahora():
    """Lanza una revisión ya (en segundo plano: si hay un envío en curso, espera su turno)."""
    threading.Thread(target=motor.tick, name="revision-manual", daemon=True).start()
    return {"ok": True}


@router.post("/acciones/enviar-ahora")
def enviar_ahora(body: NichoBody):
    conn = db.conectar()
    try:
        pub = motor.enviar_ahora(body.nicho, _plataforma_valida(body.plataforma))
        return _con_eventos(conn, pub)
    except motor.EnvioNoPosible as e:
        raise HTTPException(409, str(e))
    finally:
        conn.close()


# ── Cuentas ──────────────────────────────────────────────────

@router.post("/cuentas/simulada")
def conectar_simulada(body: NichoBody):
    conn = db.conectar()
    try:
        return cuentas.publica(cuentas.conectar(conn, body.nicho, "simulado", nombre="Cuenta de prueba (simulada)",
                                                plataforma=_plataforma_valida(body.plataforma)))
    finally:
        conn.close()


@router.get("/cuentas/tiktok/autorizar")
def autorizar_tiktok(nicho: str):
    """URL para autorizar la app en TikTok. El state queda guardado para validar la vuelta."""
    state = secrets.token_urlsafe(24)
    try:
        url = tiktok.url_autorizacion(state)
    except ValueError as e:
        raise HTTPException(409, str(e))
    conn = db.conectar()
    try:
        conn.execute("INSERT INTO oauth_estados (state, nicho, creado) VALUES (?,?,?)",
                     (state, nicho, horarios.iso(horarios.ahora())))
        return {"url": url}
    finally:
        conn.close()


@router.post("/cuentas/tiktok/conectar")
def conectar_tiktok(body: ConectarTikTokBody):
    try:
        code, state = tiktok.leer_url_de_vuelta(body.url_pegada)
    except ValueError as e:
        raise HTTPException(400, str(e))
    conn = db.conectar()
    try:
        fila = conn.execute("SELECT * FROM oauth_estados WHERE state = ?", (state,)).fetchone()
        if not fila or fila["nicho"] != body.nicho:
            raise HTTPException(400, "La URL no corresponde a una autorización pedida desde este panel para este nicho")
        conn.execute("DELETE FROM oauth_estados WHERE state = ?", (state,))
        if horarios.ahora() - datetime.fromisoformat(fila["creado"]) > ESTADO_OAUTH_VIGENCIA:
            raise HTTPException(400, "La autorización venció (más de 30 min) — vuelve a empezar")
        try:
            tokens = tiktok.canjear_codigo(code)
        except ErrorEnvio as e:
            raise HTTPException(502, e.mensaje)
        except ValueError as e:
            raise HTTPException(400, str(e))
        nombre = tiktok.nombre_usuario(tokens["access_token"])
        cuenta = cuentas.conectar(conn, body.nicho, "real", nombre=nombre, tokens=tokens)
        motor.sincronizar_en_fondo()      # CLIP-180: si publica desde AWS, el permiso nuevo llega enseguida
        return cuentas.publica(cuenta)
    finally:
        conn.close()


FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")


@router.get("/cuentas/youtube/autorizar")
def autorizar_youtube(nicho: str):
    """URL para autorizar la app en Google. Google devuelve directo a /cuentas/youtube/callback."""
    state = "yt_" + secrets.token_urlsafe(24)
    try:
        url = youtube.url_autorizacion(state)
    except ValueError as e:
        raise HTTPException(409, str(e))
    conn = db.conectar()
    try:
        conn.execute("INSERT INTO oauth_estados (state, nicho, creado) VALUES (?,?,?)",
                     (state, nicho, horarios.iso(horarios.ahora())))
        return {"url": url}
    finally:
        conn.close()


def _conectar_youtube(code: str | None, state: str | None, error: str | None) -> str:
    """Valida la vuelta de Google y conecta la cuenta; devuelve el nicho. ValueError con el motivo si algo falla."""
    if error:
        raise ValueError(f"Google no autorizó: {error}")
    if not code or not state or not state.startswith("yt_"):
        raise ValueError("La vuelta de Google no trae code/state válidos")
    conn = db.conectar()
    try:
        fila = conn.execute("SELECT * FROM oauth_estados WHERE state = ?", (state,)).fetchone()
        if not fila:
            raise ValueError("La autorización no corresponde a una pedida desde este panel")
        conn.execute("DELETE FROM oauth_estados WHERE state = ?", (state,))
        if horarios.ahora() - datetime.fromisoformat(fila["creado"]) > ESTADO_OAUTH_VIGENCIA:
            raise ValueError("La autorización venció (más de 30 min) — vuelve a empezar")
        try:
            tokens = youtube.canjear_codigo(code)
        except ErrorEnvio as e:
            raise ValueError(e.mensaje) from e
        canal_id, nombre = youtube.canal(tokens["access_token"])
        cuentas.conectar(conn, fila["nicho"], "real", nombre=nombre, tokens={**tokens, "open_id": canal_id},
                         plataforma="youtube")
        motor.sincronizar_en_fondo()
        return fila["nicho"]
    finally:
        conn.close()


@router.get("/cuentas/youtube/callback")
def callback_youtube(code: str | None = None, state: str | None = None, error: str | None = None):
    """Vuelta de Google: conecta la cuenta y regresa al panel con el resultado."""
    # CLIP-85: vuelve a la página del cliente (o a la vista de todos si no se llegó a saber cuál era)
    try:
        nicho = _conectar_youtube(code, state, error)
        destino, query = f"/publicaciones/{nicho}/youtube", {"conexion": "ok"}
    except ValueError as e:
        destino, query = "/publicaciones", {"conexion": "error", "motivo": str(e)}
    return RedirectResponse(f"{FRONTEND_URL}{destino}?{urlencode(query)}", status_code=303)


# ── Facebook Reels (CLIP-101) ────────────────────────────────

def _estado_oauth(conn, state: str, prefijo: str) -> dict:
    """Valida y consume el state de una vuelta OAuth. ValueError con el motivo."""
    if not state or not state.startswith(prefijo):
        raise ValueError("La vuelta no trae un state válido")
    fila = conn.execute("SELECT * FROM oauth_estados WHERE state = ?", (state,)).fetchone()
    if not fila:
        raise ValueError("La autorización no corresponde a una pedida desde este panel")
    conn.execute("DELETE FROM oauth_estados WHERE state = ?", (state,))
    if horarios.ahora() - datetime.fromisoformat(fila["creado"]) > ESTADO_OAUTH_VIGENCIA:
        raise ValueError("La autorización venció (más de 30 min) — vuelve a empezar")
    return dict(fila)


def _conectar_pagina(conn, nicho: str, pagina: dict) -> dict:
    cuenta = cuentas.conectar(conn, nicho, "real", nombre=pagina["nombre"], tokens=facebook.tokens_de_pagina(pagina),
                              plataforma="facebook")
    motor.sincronizar_en_fondo()
    return cuenta


@router.get("/cuentas/facebook/autorizar")
def autorizar_facebook(nicho: str):
    """URL para autorizar la app de Meta. Facebook devuelve directo a /cuentas/facebook/callback."""
    state = "fb_" + secrets.token_urlsafe(24)
    try:
        url = facebook.url_autorizacion(state)
    except ValueError as e:
        raise HTTPException(409, str(e))
    conn = db.conectar()
    try:
        conn.execute("INSERT INTO oauth_estados (state, nicho, creado) VALUES (?,?,?)",
                     (state, nicho, horarios.iso(horarios.ahora())))
        return {"url": url}
    finally:
        conn.close()


def _vuelta_facebook(code: str | None, state: str | None, error: str | None) -> tuple[str, dict]:
    """Valida la vuelta de Facebook. Una sola Página → conecta; varias → quedan para elegir en el panel.
    Devuelve (nicho, query para el panel). ValueError con el motivo si algo falla."""
    if error:
        raise ValueError(f"Facebook no autorizó: {error}")
    if not code:
        raise ValueError("La vuelta de Facebook no trae el code")
    conn = db.conectar()
    try:
        nicho = _estado_oauth(conn, state or "", "fb_")["nicho"]
        try:
            token_usuario = facebook.canjear_codigo(code)
        except ErrorEnvio as e:
            raise ValueError(e.mensaje) from e
        lista = facebook.paginas(token_usuario)
        if len(lista) == 1:
            _conectar_pagina(conn, nicho, lista[0])
            return nicho, {"conexion": "ok"}
        clave = secrets.token_urlsafe(24)
        conn.execute("DELETE FROM oauth_pendientes WHERE creado < ?",
                     (horarios.iso(horarios.ahora() - ESTADO_OAUTH_VIGENCIA),))
        conn.execute("INSERT INTO oauth_pendientes (clave, nicho, datos, creado) VALUES (?,?,?,?)",
                     (clave, nicho, json.dumps(lista), horarios.iso(horarios.ahora())))
        return nicho, {"conexion": "elegir_pagina", "clave": clave}
    finally:
        conn.close()


@router.get("/cuentas/facebook/callback")
def callback_facebook(code: str | None = None, state: str | None = None, error: str | None = None,
                      error_reason: str | None = None):
    """Vuelta de Facebook: conecta la Página (o deja elegir entre varias) y regresa al panel."""
    try:
        nicho, query = _vuelta_facebook(code, state, error_reason or error)
        destino = f"/publicaciones/{nicho}/facebook"
    except ValueError as e:
        destino, query = "/publicaciones", {"conexion": "error", "motivo": str(e)}
    return RedirectResponse(f"{FRONTEND_URL}{destino}?{urlencode(query)}", status_code=303)


def _pendiente(conn, clave: str) -> dict:
    fila = conn.execute("SELECT * FROM oauth_pendientes WHERE clave = ?", (clave,)).fetchone()
    if not fila or horarios.ahora() - datetime.fromisoformat(fila["creado"]) > ESTADO_OAUTH_VIGENCIA:
        raise HTTPException(404, "La elección de Página venció — vuelve a conectar con Facebook")
    return {"nicho": fila["nicho"], "paginas": json.loads(fila["datos"])}


@router.get("/cuentas/facebook/paginas")
def paginas_facebook(clave: str):
    """Las Páginas entre las que elegir (sin tokens)."""
    conn = db.conectar()
    try:
        p = _pendiente(conn, clave)
        return {"nicho": p["nicho"], "paginas": [{"id": x["id"], "nombre": x["nombre"]} for x in p["paginas"]]}
    finally:
        conn.close()


@router.post("/cuentas/facebook/elegir")
def elegir_pagina_facebook(body: ElegirPaginaBody):
    conn = db.conectar()
    try:
        p = _pendiente(conn, body.clave)
        pagina = next((x for x in p["paginas"] if x["id"] == body.pagina_id), None)
        if not pagina:
            raise HTTPException(400, "Esa Página no está entre las autorizadas")
        conn.execute("DELETE FROM oauth_pendientes WHERE clave = ?", (body.clave,))
        return cuentas.publica(_conectar_pagina(conn, p["nicho"], pagina))
    finally:
        conn.close()


@router.post("/cuentas/{cuenta_id}/reanudar")
def reanudar(cuenta_id: int):
    conn = db.conectar()
    try:
        return cuentas.publica(cuentas.reanudar(conn, cuenta_id))
    except cuentas.CuentaNoEncontrada:
        raise HTTPException(404, "Cuenta no encontrada")
    finally:
        conn.close()


@router.post("/cuentas/{cuenta_id}/tope")
def cambiar_tope(cuenta_id: int, body: TopeBody):
    conn = db.conectar()
    try:
        return cuentas.publica(cuentas.cambiar_tope(conn, cuenta_id, body.max_por_dia))
    except cuentas.CuentaNoEncontrada:
        raise HTTPException(404, "Cuenta no encontrada")
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@router.post("/cuentas/{cuenta_id}/ejecucion")
def cambiar_ejecucion(cuenta_id: int, body: EjecucionBody):
    """CLIP-108: quién publica esta cuenta. Volver a local cancela lo encargado y lo devuelve a la cola."""
    try:
        return cuentas.publica(motor.cambiar_ejecucion(cuenta_id, body.ejecucion))
    except cuentas.CuentaNoEncontrada:
        raise HTTPException(404, "Cuenta no encontrada")
    except delegada.CambioNoPosible as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/cuentas/{cuenta_id}/horarios")
def cambiar_horarios(cuenta_id: int, body: HorariosBody):
    conn = db.conectar()
    try:
        return cuentas.publica(cuentas.cambiar_horarios(conn, cuenta_id, body.horarios))
    except cuentas.CuentaNoEncontrada:
        raise HTTPException(404, "Cuenta no encontrada")
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()
