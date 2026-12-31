"""
api.py — Lambda clipeo-api. Solo la invoca la PC (lambda:InvokeFunction con la credencial clipeo-pc);
no tiene URL pública. Implementa el contrato de app/publicacion/remoto.py:

  {"accion": "subir",     "id"}                       → {"ok", "url"}  (PUT firmado del video, 15 min)
  {"accion": "encargar",  "encargo": {...}}           → {"ok"} | {"ok": False, "error": "no_modificable" | "video_faltante" | "conflicto"}
  {"accion": "cancelar",  "id"}                       → {"ok", "cancelado": bool}
  {"accion": "consultar", "ids": [...]}               → {"ok", "estados": [...]}
  {"accion": "cuenta",    "plataforma", "nicho", "datos": {...} | None}  → {"ok"}  (token a SSM / borrarlo)
  {"accion": "devolver_cuenta", "plataforma", "nicho"}  → {"ok", "datos": {...} | None}  (CLIP-110: token vigente; lo borra)
  {"accion": "app", "plataforma", "datos": {...}}      → {"ok"}  (CLIP-110: secretos de la app a SSM)
  {"accion": "salud"}                                 → {"ok", "dlq": n}  (CLIP-112: disparos fallidos en clipeo-dlq)
  {"accion": "directos", "objetivos": [{nicho, plataforma, usuario}]}  → {"ok", "objetivos": n}
      (CLIP-118: cuentas que vigila clipeo-vigia; cada envío es también el latido de "PC encendida".
       CLIP-156: "config" opcional con el modo y los límites de la grabación en la nube)
  {"accion": "directos_nube", "capturas": true}                   → {"ok", "capturas", "activas", "consumo"}  (CLIP-156)
  {"accion": "directo_archivos", "captura"}           → {"ok", "archivos": [{nombre, bytes, url}]}  (GET firmado, 1 h)
  {"accion": "directo_borrar", "captura"}             → {"ok", "borrados": n}  (la PC ya lo tiene completo;
      CLIP-176: si es de un cliente que también trae la máquina, se conserva 7 días y deja de listarse)
  {"accion": "dueno", "nicho"}                         → {"ok", "dueno": "pc" | "nube"}
  {"accion": "dueno", "nicho", "valor": "nube"}        → cierra la PC para ese cliente (CLIP-180). No hay camino de vuelta.
  {"accion": "alerta", "asunto", "texto"}             → {"ok"}  (CLIP-120: aviso de la PC por clipeo-alertas)

CLIP-180: cada cliente tiene un solo dueño. Lo que cambia algo se rechaza ("otro_dueno") si no lo pide el dueño. Quién llama se
sabe por el alias con que invocaron la función (la máquina solo tiene permiso para `clipeo-api:nube`), no por el mensaje.

Nunca se registra el evento recibido: puede traer tokens.
"""

from datetime import datetime, timedelta, timezone

from clipeo_nube import almacen as a
from clipeo_nube import directos_nube as d

PLATAFORMAS = ("facebook", "tiktok", "youtube")   # CLIP-110
CAMPOS_TOKEN = ("open_id", "access_token", "access_vence", "refresh_token", "refresh_vence", "conexion")
SECRETOS_APP = {"tiktok": ("client_key", "client_secret"), "youtube": ("client_id", "client_secret"),
                "facebook": ("app_id", "app_secret")}
DE_LA_APP = ("redirect_uri", "config_id")   # CLIP-180: no son secretos; la máquina los usa para reconectar
LIMITE_VERIFICANDO = timedelta(minutes=15)   # una verificación programada que no llegó (DLQ) se pide a mano
LIMITE_ENVIANDO = timedelta(minutes=16)  # la Lambda publicadora dura como máximo 15 min
_CAMPOS_ENCARGO = ("plataforma", "nicho", "slot", "titulo", "texto", "metadatos", "duracion_s")


PC, NUBE = "pc", "nube"


def quien_llama(contexto) -> str:
    partes = str(getattr(contexto, "invoked_function_arn", "") or "").split(":")
    return NUBE if len(partes) == 8 and partes[7] == NUBE else PC


def dueno_de(nicho: str) -> str:
    return (a.leer(f"dueno:{nicho}") or {}).get("dueno") or PC


def _ajeno(accion: str, evento: dict, origen: str) -> bool:
    """¿Pide cambiar algo de un cliente que maneja el otro lado? También mira de quién es el encargo que ya existe."""
    if accion == "app":      # los secretos de las apps son de todos los clientes
        return origen != PC
    nichos = set()
    if accion in ("cuenta", "devolver_cuenta"):
        nichos.add(evento["nicho"])
    elif accion == "encargar":
        nichos.add(evento["encargo"].get("nicho"))
    elif accion == "directo_borrar":
        nichos.add((d.leer_estado(d.validar_captura(evento["captura"])) or {}).get("nicho"))
    if accion in ("subir", "cancelar", "encargar"):
        nichos.add((a.leer(evento["encargo"]["id"] if accion == "encargar" else evento["id"]) or {}).get("nicho"))
    return any(n and dueno_de(n) != origen for n in nichos)


def dueno(nicho: str, valor: str | None, origen: str) -> dict:
    actual = dueno_de(nicho)
    if valor is None or valor == actual:
        return {"ok": True, "dueno": actual}
    if valor != NUBE or origen != PC or not nicho:
        return {"ok": False, "error": "dueno", "mensaje": "un cliente solo puede pasar de la PC a la nube"}
    a.actualizar(f"dueno:{nicho}", {"dueno": NUBE, "desde": a.iso(a.ahora())})
    datos = a.leer_json(a.PARAM_OBJETIVOS)
    if datos:      # el vigía deja de esperar a la PC para grabar a este cliente
        for o in datos.get("objetivos") or []:
            if o.get("nicho") == nicho:
                o["dueno"] = NUBE
        a.guardar_json(a.PARAM_OBJETIVOS, datos)
    return {"ok": True, "dueno": NUBE}


def handler(evento, contexto=None):
    accion, origen = (evento or {}).get("accion"), quien_llama(contexto)
    if accion == "dueno":
        return dueno(evento["nicho"], evento.get("valor"), origen)
    if _ajeno(accion, evento or {}, origen):
        return {"ok": False, "error": "otro_dueno", "mensaje": "la nube maneja este cliente" if origen == PC
                else "este cliente todavía lo maneja la PC"}
    if accion == "subir":
        return {"ok": True, "url": a.url_subida(evento["id"])}
    if accion == "encargar":
        return encargar(evento["encargo"])
    if accion == "cancelar":
        return {"ok": True, "cancelado": cancelar(evento["id"])}
    if accion == "consultar":
        return {"ok": True, "estados": consultar(evento.get("ids") or [])}
    if accion == "cuenta":
        return cuenta(evento["plataforma"], evento["nicho"], evento.get("datos"))
    if accion == "devolver_cuenta":
        return devolver_cuenta(evento["plataforma"], evento["nicho"])
    if accion == "app":
        return app(evento["plataforma"], evento["datos"])
    if accion == "salud":
        return {"ok": True, "dlq": a.mensajes_dlq()}
    if accion == "alerta":
        return {"ok": alerta(evento.get("asunto"), evento.get("texto"))}
    if accion == "directos":
        return directos(evento.get("objetivos") or [], evento.get("config"), origen)
    if accion == "directos_nube":
        return directos_nube(evento.get("capturas", True), origen)
    if accion == "directo_archivos":
        return {"ok": True, "archivos": d.archivos(evento["captura"])}
    if accion == "directo_borrar":
        return directo_borrar(evento["captura"])
    return {"ok": False, "error": "accion_desconocida", "mensaje": f"acción no soportada: {accion}"}


def _hora_utc(hora: str) -> datetime:
    t = datetime.fromisoformat(hora)
    if t.tzinfo is None:
        raise ValueError("la hora del encargo debe traer zona horaria")
    return t.astimezone(timezone.utc)


def encargar(enc: dict) -> dict:
    eid, version = enc["id"], int(enc["version"])
    if enc.get("plataforma") not in PLATAFORMAS:
        return {"ok": False, "error": "plataforma", "mensaje": f"el remoto aún no publica {enc.get('plataforma')}"}
    hora = _hora_utc(enc["hora"])
    datos = {k: enc.get(k) for k in _CAMPOS_ENCARGO}
    actual = a.leer(eid)

    if actual and datos["duracion_s"] is None:      # CLIP-180: quien reprograma puede no tener el video a mano
        datos.pop("duracion_s")
    if actual is None:
        if not a.video_existe(eid):
            return {"ok": False, "error": "video_faltante", "mensaje": "el video del encargo no está subido"}
        a.crear({"id": eid, "version": version, "estado": a.PROGRAMADO, "hora": a.iso(hora),
                 "creado": a.iso(a.ahora()), **datos})
        actual = a.leer(eid)
    elif actual["estado"] in (a.ENVIANDO, a.VERIFICANDO, a.TERMINADO):
        return {"ok": False, "error": "no_modificable", "mensaje": f"el encargo ya salió ({actual['estado']})"}
    elif version > actual["version"] or actual["estado"] == a.CANCELADO:
        if not a.video_existe(eid):
            return {"ok": False, "error": "video_faltante", "mensaje": "el video del encargo no está subido"}
        ok = a.actualizar(
            eid, {"version": max(version, actual["version"]), "estado": a.PROGRAMADO, "hora": a.iso(hora), **datos},
            condicion="(#e = :c_prog OR #e = :c_canc) AND #v = :c_ver",
            valores={":c_prog": a.PROGRAMADO, ":c_canc": a.CANCELADO, ":c_ver": actual["version"]})
        if not ok:
            nuevo = a.leer(eid) or {}
            if nuevo.get("estado") in (a.ENVIANDO, a.VERIFICANDO, a.TERMINADO):
                return {"ok": False, "error": "no_modificable", "mensaje": f"el encargo ya salió ({nuevo['estado']})"}
            return {"ok": False, "error": "conflicto", "mensaje": "el encargo cambió a la vez; se reintenta"}
        actual = a.leer(eid)
    # Misma versión ya programada (reintento de la PC): se vuelve a asegurar la programación (idempotente).
    if actual["estado"] == a.PROGRAMADO:
        efectiva = a.programar(eid, actual["version"], datetime.fromisoformat(actual["hora"]))
        if efectiva != actual["hora"]:
            a.actualizar(eid, {"hora": efectiva}, condicion="#e = :c_prog", valores={":c_prog": a.PROGRAMADO})
    return {"ok": True}


def cancelar(eid: str) -> bool:
    actual = a.leer(eid)
    if actual is None or actual["estado"] == a.CANCELADO:
        return True
    if actual["estado"] != a.PROGRAMADO:
        return False
    if not a.actualizar(eid, {"estado": a.CANCELADO, "cancelado_en": a.iso(a.ahora())},
                        condicion="#e = :c_prog", valores={":c_prog": a.PROGRAMADO}):
        return (a.leer(eid) or {}).get("estado") == a.CANCELADO
    a.desprogramar(eid)
    a.borrar_video(eid)
    return True


def consultar(ids: list[str]) -> list[dict]:
    estados = []
    limite = a.iso(a.ahora() - LIMITE_ENVIANDO)
    for it in a.leer_varios(ids):
        if it["estado"] == a.ENVIANDO and (it.get("enviando_desde") or "") < limite:
            # La Lambda publicadora murió a media publicación: se le pregunta a la plataforma (nunca se reenvía).
            pedida = a.actualizar(
                it["id"], {"recuperacion_pedida": a.iso(a.ahora())},
                condicion="#e = :c_env AND (attribute_not_exists(recuperacion_pedida) OR recuperacion_pedida < :c_lim)",
                valores={":c_env": a.ENVIANDO, ":c_lim": limite})
            if pedida:
                a.pedir_recuperacion(it["id"])
        elif it["estado"] == a.VERIFICANDO and (it.get("verificar_en") or "") < a.iso(a.ahora() - LIMITE_VERIFICANDO):
            # La verificación programada no llegó (falla del Scheduler): se pide ahora (consulta, nunca reenvía).
            pedida = a.actualizar(it["id"], {"verificar_en": a.iso(a.ahora() + LIMITE_VERIFICANDO)},
                                  condicion="#e = :c_ver", valores={":c_ver": a.VERIFICANDO})
            if pedida:
                a.pedir_recuperacion(it["id"], modo="verificar")
        estados.append({k: it.get(k) for k in (
            "id", "estado", "version", "resultado", "mensaje", "codigo", "publish_id", "enviada_en",
            "confirmada_en", "cuenta")} | {"eventos": it.get("eventos") or []})
    return estados


def _sello(valor: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def cuenta(plataforma: str, nicho: str, datos: dict | None) -> dict:
    """Guarda (o borra) el token de la cuenta. CLIP-110, dueño único: si el remoto ya tiene un token con un
    sello de conexión igual o más nuevo (lo pudo renovar), no se pisa con la copia de la PC."""
    if not datos:
        a.borrar_cuenta(plataforma, nicho)
        return {"ok": True}
    nuevo = {k: datos.get(k) for k in CAMPOS_TOKEN}
    actual = a.leer_cuenta(plataforma, nicho)
    if actual and actual.get("access_token"):
        sello_actual, sello_nuevo = _sello(actual.get("conexion")), _sello(nuevo.get("conexion"))
        if sello_actual and (not sello_nuevo or sello_nuevo <= sello_actual):
            return {"ok": True, "aceptado": False}
    a.guardar_cuenta(plataforma, nicho, nuevo)
    return {"ok": True, "aceptado": True}


def devolver_cuenta(plataforma: str, nicho: str) -> dict:
    datos = a.leer_cuenta(plataforma, nicho)
    a.borrar_cuenta(plataforma, nicho)
    return {"ok": True, "datos": {k: v for k, v in (datos or {}).items() if k != "conexion"} or None}


def app(plataforma: str, datos: dict) -> dict:
    campos = SECRETOS_APP.get(plataforma)
    if not campos or not all(datos.get(k) for k in campos):
        return {"ok": False, "error": "app", "mensaje": f"faltan secretos de la app de {plataforma}"}
    previo = a.leer_app(plataforma) or {}      # la PC renueva solo los secretos: lo demás se conserva
    extra = {k: datos.get(k) or previo.get(k) for k in DE_LA_APP}
    a.guardar_app(plataforma, {**{k: datos[k] for k in campos}, **{k: v for k, v in extra.items() if v}})
    return {"ok": True}


def directos(objetivos: list[dict], config: dict | None = None, origen: str = PC) -> dict:
    """CLIP-118: guarda las cuentas de directo activas que vigila clipeo-vigia y la hora de este envío (latido:
    mientras la PC lo manda, su propio vigilante graba y la nube no avisa). CLIP-180: cada lado solo cambia las cuentas de
    sus clientes; las del otro se conservan. El latido y la configuración los manda la PC."""
    previo = a.leer_json(a.PARAM_OBJETIVOS) or {}
    duenos = {n: dueno_de(n) for n in {str(o.get("nicho") or "") for o in [*objetivos, *(previo.get("objetivos") or [])]}}
    limpios = [{**{k: v for k, v in o.items() if k != "dueno"}, **({"dueno": NUBE} if origen == PC else {})}
               for o in previo.get("objetivos") or [] if duenos[str(o.get("nicho") or "")] != origen]
    vistos = {(o["plataforma"], o["usuario"]) for o in limpios}
    objetivos = [o for o in objetivos if duenos[str(o.get("nicho") or "")] == origen]
    for o in objetivos:
        plataforma, usuario = str(o.get("plataforma") or ""), str(o.get("usuario") or "").lstrip("@").lower()
        if not plataforma or not usuario or (plataforma, usuario) in vistos:
            continue
        vistos.add((plataforma, usuario))
        limpios.append({"nicho": str(o.get("nicho") or ""), "plataforma": plataforma, "usuario": usuario,
                        **({"dueno": NUBE} if origen == NUBE else {})})
    datos = {"objetivos": limpios, "latido": a.iso(a.ahora())}
    if origen == NUBE:
        datos = {**previo, "objetivos": limpios}
    elif config:   # CLIP-156
        datos["config"] = d.configuracion({"config": config})
    a.guardar_json(a.PARAM_OBJETIVOS, datos)
    return {"ok": True, "objetivos": len(limpios)}


def directos_nube(con_capturas: bool = True, origen: str = PC) -> dict:
    """CLIP-156: lo que la PC necesita saber: capturas guardadas, cuentas que se graban ahora y horas usadas.
    `con_capturas=False` evita listar S3 (la PC solo pregunta quién graba)."""
    objetivos = (a.leer_json(a.PARAM_OBJETIVOS) or {}).get("objetivos") or []
    turnos = {it["id"]: it for it in a.leer_varios([d.clave_turno(o["plataforma"], o["usuario"]) for o in objetivos])}
    activas = [f"{o['plataforma']}:{o['usuario']}" for o in objetivos
               if d.turno_vigente(turnos.get(d.clave_turno(o["plataforma"], o["usuario"])))]
    ajenas = [f"{o['plataforma']}:{o['usuario']}" for o in objetivos if (o.get("dueno") or PC) != origen]
    capturas = d.capturas() if con_capturas else []
    duenos = {n: dueno_de(n) for n in {c.get("nicho") for c in capturas} if n}
    return {"ok": True, "capturas": [c for c in capturas if duenos.get(c.get("nicho"), PC) == origen], "activas": activas,
            "ajenas": ajenas, "consumo": d.consumo(objetivos)}      # ajenas: CLIP-180, las graba y procesa el otro lado


def directo_borrar(captura: str) -> dict:
    """Nunca borra lo que se está grabando."""
    estado = d.leer_estado(d.validar_captura(captura)) or {}
    if estado.get("usuario"):
        turno = a.leer(d.clave_turno(estado["plataforma"], estado["usuario"]))
        if d.turno_vigente(turno) and turno.get("captura") == captura:
            return {"ok": False, "error": "grabando", "mensaje": "ese directo todavía se está grabando"}
    return {"ok": True, "borrados": d.entregar(captura, estado) if estado else d.borrar(captura)}


def alerta(asunto: str | None, texto: str | None) -> bool:
    """CLIP-120: la PC avisa al operador por el tema clipeo-alertas (p. ej. Claude Code sin sesión). El asunto de SNS
    debe ser ASCII y de hasta 100 caracteres; el cuerpo se recorta para no abusar del canal."""
    import unicodedata
    asunto = unicodedata.normalize("NFKD", asunto or "Clipeo: aviso de la PC").encode("ascii", "ignore").decode()
    asunto = " ".join(asunto.split())[:100] or "Clipeo: aviso de la PC"
    return a.avisar(asunto, (texto or "")[:4000])
