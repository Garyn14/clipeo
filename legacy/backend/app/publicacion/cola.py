"""
cola.py — La cola de publicación y las transiciones de estado de cada publicación.

Estados:
  en_cola ─▶ enviando ─▶ en_bandeja   (fin: TikTok confirmó el borrador / YouTube procesó el video)
                     ├─▶ en_cola   (error reintentable / cuenta pausada o a reconectar)
                     ├─▶ error     (no reintentable, o se agotaron los reintentos)
                     └─▶ sin_confirmar (no se pudo saber si llegó)
  en_cola ─▶ cancelado  (clip descartado/editado, o quitado a mano)

CLIP-108 · cuentas en ejecución 'remoto' (publicación delegada, ver delegada.py):
  en_cola ─▶ encargada ─▶ en_bandeja | error | sin_confirmar   (resultado que trae el remoto)
                      ├─▶ en_cola    (reintentable / problema de la cuenta / vuelta a local)
                      └─▶ cancelado  (descartado o quitado: se cancela también en el remoto)
  remoto_pendiente = 1 mientras pueda existir un encargo vivo en el remoto: nada local lo envía
  y su resultado se aplica aunque el clip ya figure cancelado (nunca se pierde lo publicado).

error y sin_confirmar solo salen por acción manual (reintentar / marcar recibido): un
borrador repetido es peor que uno que falta, así que nunca se reenvía a ciegas.
Cada cambio de estado queda como evento (trazabilidad).
"""

import json
import os
import sqlite3
from datetime import datetime, timedelta

from app.publicacion import db
from app.publicacion.horarios import ahora, dia, iso
from core.config_local import ruta_guardada

PLATAFORMA = "tiktok"   # default de las funciones (la primera plataforma); el motor pasa la de cada cuenta
MAX_INTENTOS = 3
PRIORIDAD_DIAS = 4   # CLIP-127: si en este tiempo no salió, pierde la prioridad y vuelve a su lugar
EN_FILA = ("en_cola", "encargada")   # CLIP-108: lo que todavía espera su turno (orden de la cola)
_SIN_REMOTO = {"remoto_id": None, "remoto_version": None, "remoto_hora": None, "remoto_pendiente": 0}


class TransicionInvalida(Exception):
    pass


class PublicacionNoEncontrada(Exception):
    pass


# ── Eventos ──────────────────────────────────────────────────

def registrar_evento(conn: sqlite3.Connection, publicacion_id: int | None, tipo: str, mensaje: str,
                     detalle: dict | None = None, cuenta_id: int | None = None) -> None:
    conn.execute(
        "INSERT INTO eventos (publicacion_id, cuenta_id, ts, tipo, mensaje, detalle) VALUES (?,?,?,?,?,?)",
        (publicacion_id, cuenta_id, iso(ahora()), tipo, mensaje,
         json.dumps(detalle, ensure_ascii=False) if detalle else None),
    )


def eventos(conn: sqlite3.Connection, publicacion_id: int) -> list[dict]:
    filas = conn.execute(
        "SELECT ts, tipo, mensaje, detalle FROM eventos WHERE publicacion_id = ? ORDER BY id",
        (publicacion_id,),
    ).fetchall()
    return [{**dict(f), "detalle": json.loads(f["detalle"]) if f["detalle"] else None} for f in filas]


# ── Lectura ──────────────────────────────────────────────────

def obtener(conn: sqlite3.Connection, pub_id: int) -> dict:
    fila = conn.execute("SELECT * FROM publicaciones WHERE id = ?", (pub_id,)).fetchone()
    if not fila:
        raise PublicacionNoEncontrada(pub_id)
    return dict(fila)


def listar(conn: sqlite3.Connection, nicho: str | None = None, estado: str | None = None,
           plataforma: str = PLATAFORMA) -> list[dict]:
    sql, args = "SELECT * FROM publicaciones WHERE plataforma = ?", [plataforma]
    if nicho:
        sql += " AND nicho = ?"
        args.append(nicho)
    if estado:
        sql += " AND estado = ?"
        args.append(estado)
    sql += " ORDER BY CASE WHEN estado IN ('en_cola', 'encargada') THEN 0 ELSE 1 END, " \
           "CASE WHEN estado IN ('en_cola', 'encargada') THEN orden END, " \
           "COALESCE(enviada_en, actualizada_en) DESC"
    return [dict(f) for f in conn.execute(sql, args).fetchall()]


def fuente_de(pub: dict) -> dict | None:
    """CLIP-36: la fuente del clip (medios de terceros), leída del .json técnico junto al .mp4."""
    try:
        meta = json.loads(ruta_guardada(pub["ruta_video"]).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return meta.get("fuente") if isinstance(meta, dict) else None


def primero_enviable(conn: sqlite3.Connection, nicho: str, plataforma: str = PLATAFORMA) -> dict | None:
    """El primero de la cola que no esté excluido (R-01); los excluidos se cancelan en el camino
    (alguien pudo pedir el retiro después de que se aprobó el clip)."""
    from core import exclusion
    while True:
        pub = primero_en_cola(conn, nicho, plataforma)
        motivo = exclusion.motivo_fuente(fuente_de(pub)) if pub else None
        if not motivo:
            return pub
        with db.transaccion(conn):
            _cambiar(conn, pub, "cancelado", f"excluido (R-01): {motivo}")


def primero_en_cola(conn: sqlite3.Connection, nicho: str, plataforma: str = PLATAFORMA) -> dict | None:
    fila = conn.execute(
        "SELECT * FROM publicaciones WHERE plataforma = ? AND nicho = ? AND estado = 'en_cola' "
        "AND remoto_pendiente = 0 ORDER BY orden LIMIT 1",
        (plataforma, nicho),
    ).fetchone()
    return dict(fila) if fila else None


def slots_ocupados(conn: sqlite3.Connection, nicho: str, plataforma: str = PLATAFORMA) -> set[str]:
    filas = conn.execute(
        f"SELECT slot FROM publicaciones WHERE plataforma = ? AND nicho = ? AND slot IS NOT NULL "
        f"AND estado IN {db.ESTADOS_OCUPAN_SLOT!r}",
        (plataforma, nicho),
    ).fetchall()
    return {f["slot"] for f in filas}


def ultimo_envio(conn: sqlite3.Connection, nicho: str, plataforma: str = PLATAFORMA) -> datetime | None:
    fila = conn.execute(
        f"SELECT MAX(enviada_en) AS t FROM publicaciones WHERE plataforma = ? AND nicho = ? "
        f"AND estado IN {db.ESTADOS_OCUPAN_SLOT!r}",
        (plataforma, nicho),
    ).fetchone()
    return datetime.fromisoformat(fila["t"]) if fila and fila["t"] else None


def envios_por_dia(conn: sqlite3.Connection, nicho: str, plataforma: str = PLATAFORMA) -> dict[str, int]:
    """CLIP-102: envíos por día calendario de Lima (por horario y a mano) que cuentan para el tope."""
    filas = conn.execute(
        f"SELECT enviada_en FROM publicaciones WHERE plataforma = ? AND nicho = ? AND enviada_en IS NOT NULL "
        f"AND estado IN {db.ESTADOS_OCUPAN_SLOT!r}",
        (plataforma, nicho),
    ).fetchall()
    conteo: dict[str, int] = {}
    for f in filas:
        d = dia(datetime.fromisoformat(f["enviada_en"]))
        conteo[d] = conteo.get(d, 0) + 1
    return conteo


# ── Cambios de estado ────────────────────────────────────────

def _cambiar(conn: sqlite3.Connection, pub: dict, nuevo: str, mensaje: str,
             detalle: dict | None = None, **campos) -> None:
    campos["estado"] = nuevo
    campos["actualizada_en"] = iso(ahora())
    sets = ", ".join(f"{k} = ?" for k in campos)
    conn.execute(f"UPDATE publicaciones SET {sets} WHERE id = ?", (*campos.values(), pub["id"]))
    registrar_evento(conn, pub["id"], "transicion", f"{pub['estado']} → {nuevo}: {mensaje}", detalle)


def _orden_al_final(conn: sqlite3.Connection, nicho: str, plataforma: str) -> float:
    fila = conn.execute(
        "SELECT MAX(COALESCE(orden_normal, orden)) AS m FROM publicaciones WHERE plataforma = ? AND nicho = ? "
        "AND estado IN ('en_cola', 'encargada')",
        (plataforma, nicho),
    ).fetchone()
    return (fila["m"] or 0) + 1


def _orden_al_frente(conn: sqlite3.Connection, nicho: str, plataforma: str) -> float:
    fila = conn.execute(
        "SELECT MIN(orden) AS m FROM publicaciones WHERE plataforma = ? AND nicho = ? "
        "AND estado IN ('en_cola', 'encargada')",
        (plataforma, nicho),
    ).fetchone()
    return (fila["m"] if fila["m"] is not None else 1) - 1


def encolar(conn: sqlite3.Connection, session_id: str, clip_id: str, nicho: str,
            ruta_video: str, titulo: str | None, texto: str | None = None, *,
            plataforma: str = PLATAFORMA, metadatos: dict | None = None) -> dict:
    """Idempotente: aprobar dos veces no duplica. Un clip cancelado (editado) vuelve al final.
    `texto` (lo que se muestra/pega) y `metadatos` (lo que va por la API) quedan congelados con el envío."""
    meta = json.dumps(metadatos, ensure_ascii=False) if metadatos else None
    with db.transaccion(conn):
        fila = conn.execute(
            "SELECT * FROM publicaciones WHERE plataforma = ? AND session_id = ? AND clip_id = ?",
            (plataforma, session_id, clip_id),
        ).fetchone()
        if fila:
            pub = dict(fila)
            if pub["estado"] == "cancelado":
                # CLIP-108: si el remoto aún puede tener su encargo, se conserva el id (se reprograma, no se duplica)
                remoto = {} if pub["remoto_pendiente"] else _SIN_REMOTO
                _cambiar(conn, pub, "en_cola", "aprobado de nuevo", orden=_orden_al_final(conn, nicho, plataforma),
                         ruta_video=ruta_video, titulo=titulo, texto=texto, metadatos=meta, intentos=0, slot=None,
                         publish_id=None, sesion_subida=None, error_codigo=None, error_mensaje=None,
                         prioridad_hasta=None, orden_normal=None, prioridad_motivo=None, prioridad_auto=0,
                         orden_manual=0, **remoto)
            return obtener(conn, pub["id"])

        momento = iso(ahora())
        cur = conn.execute(
            "INSERT INTO publicaciones (plataforma, session_id, clip_id, nicho, ruta_video, titulo, texto, metadatos, "
            "orden, estado, encolada_en, actualizada_en) VALUES (?,?,?,?,?,?,?,?,?, 'en_cola', ?, ?)",
            (plataforma, session_id, clip_id, nicho, ruta_video, titulo, texto, meta,
             _orden_al_final(conn, nicho, plataforma), momento, momento),
        )
        registrar_evento(conn, cur.lastrowid, "transicion", "encolado al aprobar el clip",
                         {"session_id": session_id, "clip_id": clip_id, "nicho": nicho})
        return obtener(conn, cur.lastrowid)


def cancelar_por_clip(conn: sqlite3.Connection, session_id: str, clip_id: str, motivo: str) -> bool:
    """Clip descartado o editado en la revisión: sale de las colas de todas las plataformas
    en las que todavía no se envió. True si alguno estaba encargado al remoto (hay que cancelarlo allá)."""
    remoto = False
    with db.transaccion(conn):
        for fila in conn.execute(
            "SELECT * FROM publicaciones WHERE session_id = ? AND clip_id = ? "
            "AND estado IN ('en_cola', 'encargada')",
            (session_id, clip_id),
        ).fetchall():
            _cambiar(conn, dict(fila), "cancelado", motivo)
            remoto = remoto or bool(fila["remoto_pendiente"])
    return remoto


# ── CLIP-127: prioridad (temas del momento) ──────────────────

def _dar_prioridad(conn: sqlite3.Connection, pub: dict) -> None:
    """Al inicio de su cola, detrás de los que ya tienen prioridad (salen en el orden en que se aprobaron)."""
    ultimo = conn.execute(
        "SELECT MAX(orden) AS m FROM publicaciones WHERE plataforma = ? AND nicho = ? "
        "AND estado IN ('en_cola', 'encargada') AND prioridad_hasta IS NOT NULL AND prioridad_auto = 0",
        (pub["plataforma"], pub["nicho"])).fetchone()["m"]
    if ultimo is None:
        orden = _orden_al_frente(conn, pub["nicho"], pub["plataforma"])
    else:   # se corre un lugar lo que está hasta ahí y se ocupa el hueco
        conn.execute("UPDATE publicaciones SET orden = orden - 1 WHERE plataforma = ? AND nicho = ? "
                     "AND estado IN ('en_cola', 'encargada') AND orden <= ?",
                     (pub["plataforma"], pub["nicho"], ultimo))
        orden = ultimo
    vence = iso(ahora() + timedelta(days=PRIORIDAD_DIAS))
    conn.execute("UPDATE publicaciones SET orden = ?, orden_normal = ?, prioridad_hasta = ?, actualizada_en = ? "
                 "WHERE id = ?", (orden, pub["orden"], vence, iso(ahora()), pub["id"]))
    registrar_evento(conn, pub["id"], "prioridad", f"va primero en la cola hasta el {vence[:10]}")


def _quitar_prioridad(conn: sqlite3.Connection, pub: dict, mensaje: str) -> None:
    conn.execute("UPDATE publicaciones SET orden = COALESCE(orden_normal, orden), orden_normal = NULL, "
                 "prioridad_hasta = NULL, prioridad_motivo = NULL, prioridad_auto = 0, orden_manual = 0, "
                 "actualizada_en = ? WHERE id = ?", (iso(ahora()), pub["id"]))
    registrar_evento(conn, pub["id"], "prioridad", mensaje)


def _fijar_orden(conn: sqlite3.Connection, session_id: str, clip_id: str) -> None:
    conn.execute("UPDATE publicaciones SET orden_manual = 1 WHERE session_id = ? AND clip_id = ? "
                 "AND estado IN ('en_cola', 'encargada')", (session_id, clip_id))


def fijar_orden(conn: sqlite3.Connection, session_id: str, clip_id: str) -> None:
    """CLIP-160: el operador decidió el lugar de este clip; la revisión diaria no lo mueve."""
    with db.transaccion(conn):
        _fijar_orden(conn, session_id, clip_id)


def es_del_operador(pub: dict) -> bool:
    """Lo ordenó el operador: a mano, o con prioridad al aprobarlo."""
    return bool(pub["orden_manual"] or (pub["prioridad_hasta"] and not pub["prioridad_auto"]))


def _intercalar(elegidos: list[int], resto: list[tuple[int, float, bool]]) -> dict[int, float]:
    """id → lugar nuevo de cada elegido: tras lo que el operador puso al inicio, un tema sí y un clip normal no.
    `resto`: (id, lugar, es del operador), en orden; no cambia de lugar. Puro."""
    ultimo, i = None, 0
    while i < len(resto) and resto[i][2]:
        ultimo, i = resto[i][1], i + 1
    lugares = {}
    for pub_id in elegidos:
        if i < len(resto):
            siguiente = resto[i][1]
            lugares[pub_id] = siguiente - 1 if ultimo is None else (ultimo + siguiente) / 2
            ultimo, i = siguiente, i + 1
        else:
            ultimo = lugares[pub_id] = (ultimo or 0) + 1
    return lugares


def aplicar_temas(conn: sqlite3.Connection, nicho: str, temas: dict[tuple[str, str], tuple[str, str]]) -> dict:
    """
    CLIP-160: deja adelantados solo los clips de `temas` ({(session_id, clip_id): (tema, hasta ISO)}) en todas las colas
    del cliente, empezando por el que vence antes. Lo que la revisión había adelantado y ya no está vuelve a su lugar.
    """
    nuevos, devueltos, remoto = set(), set(), False
    with db.transaccion(conn):
        for plataforma in db.PLATAFORMAS:
            fila = en_fila(conn, nicho, plataforma)
            normal = {p["id"]: p["orden_normal"] if p["prioridad_auto"] else p["orden"] for p in fila}
            clave = {p["id"]: (p["session_id"], p["clip_id"]) for p in fila}
            fila.sort(key=lambda p: normal[p["id"]])
            elegidos = sorted((p["id"] for p in fila if clave[p["id"]] in temas and not es_del_operador(p)),
                              key=lambda i: temas[clave[i]][1])
            lugares = _intercalar(elegidos, [(p["id"], normal[p["id"]], es_del_operador(p))
                                             for p in fila if p["id"] not in elegidos])
            for p in fila:
                if p["id"] in lugares:
                    tema, hasta = temas[clave[p["id"]]]
                    lugar = lugares[p["id"]]
                    if (lugar, hasta, tema) == (p["orden"], p["prioridad_hasta"], p["prioridad_motivo"]):
                        continue
                    conn.execute("UPDATE publicaciones SET orden = ?, orden_normal = ?, prioridad_hasta = ?, "
                                 "prioridad_motivo = ?, prioridad_auto = 1, actualizada_en = ? WHERE id = ?",
                                 (lugar, normal[p["id"]], hasta, tema, iso(ahora()), p["id"]))
                    if not p["prioridad_auto"]:
                        nuevos.add(clave[p["id"]])
                        registrar_evento(conn, p["id"], "prioridad",
                                         f"adelantado por la revisión diaria: {tema} (hasta el {hasta[:10]})")
                elif p["prioridad_auto"]:
                    devueltos.add(clave[p["id"]])
                    _quitar_prioridad(conn, p, "la revisión diaria ya no lo adelanta: vuelve a su lugar en la cola")
                else:
                    continue
                remoto = remoto or bool(p["remoto_pendiente"])
    return {"nuevos": nuevos, "devueltos": devueltos, "remoto": remoto}


def priorizar_clip(conn: sqlite3.Connection, session_id: str, clip_id: str, activa: bool) -> list[dict]:
    """Pone (o quita) la prioridad del clip en todas las plataformas donde todavía espera. Devuelve lo que cambió."""
    with db.transaccion(conn):
        filas = conn.execute(
            "SELECT * FROM publicaciones WHERE session_id = ? AND clip_id = ? AND estado IN ('en_cola', 'encargada') "
            f"AND prioridad_hasta IS {'NULL' if activa else 'NOT NULL'}", (session_id, clip_id)).fetchall()
        for f in filas:
            if activa:
                _dar_prioridad(conn, dict(f))
            else:
                _quitar_prioridad(conn, dict(f), "prioridad quitada a mano: vuelve a su lugar en la cola")
        _fijar_orden(conn, session_id, clip_id)
    return [obtener(conn, f["id"]) for f in filas]


def vencer_prioridades(conn: sqlite3.Connection, momento: datetime) -> int:
    """Lo que no salió a tiempo pierde la prioridad y vuelve al lugar que le tocaba."""
    with db.transaccion(conn):
        filas = [dict(f) for f in conn.execute(
            "SELECT * FROM publicaciones WHERE estado IN ('en_cola', 'encargada') AND prioridad_hasta IS NOT NULL"
        ).fetchall()]
        vencidas = [f for f in filas if datetime.fromisoformat(f["prioridad_hasta"]) <= momento]
        for f in vencidas:
            motivo = (f"pasó la fecha del tema «{f['prioridad_motivo']}»" if f["prioridad_auto"]
                      else f"pasaron {PRIORIDAD_DIAS} días sin salir")
            _quitar_prioridad(conn, f, f"{motivo}: vuelve a su lugar en la cola")
    return len(vencidas)


def quitar(conn: sqlite3.Connection, pub_id: int) -> dict:
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        if pub["estado"] not in ("en_cola", "encargada", "error"):
            raise TransicionInvalida(f"No se puede quitar una publicación en estado {pub['estado']}")
        _cambiar(conn, pub, "cancelado", "quitado a mano desde el panel")
    return obtener(conn, pub_id)


def mover(conn: sqlite3.Connection, pub_id: int, direccion: str) -> dict:
    """Intercambia el lugar con el vecino de arriba/abajo en la cola."""
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        if pub["estado"] not in EN_FILA:
            raise TransicionInvalida("Solo se reordena lo que está en cola")
        if direccion == "arriba":
            vecino = conn.execute(
                "SELECT * FROM publicaciones WHERE plataforma = ? AND nicho = ? "
                "AND estado IN ('en_cola', 'encargada') AND orden < ? ORDER BY orden DESC LIMIT 1", (pub["plataforma"], pub["nicho"], pub["orden"]),
            ).fetchone()
        elif direccion == "abajo":
            vecino = conn.execute(
                "SELECT * FROM publicaciones WHERE plataforma = ? AND nicho = ? "
                "AND estado IN ('en_cola', 'encargada') AND orden > ? ORDER BY orden ASC LIMIT 1", (pub["plataforma"], pub["nicho"], pub["orden"]),
            ).fetchone()
        else:
            raise ValueError("direccion debe ser 'arriba' o 'abajo'")
        if vecino:
            # CLIP-160: si lo había adelantado la revisión, desde ahora se queda donde lo puso el operador
            conn.execute("UPDATE publicaciones SET orden = ?" + (
                ", orden_normal = NULL, prioridad_hasta = NULL, prioridad_motivo = NULL, prioridad_auto = 0"
                if pub["prioridad_auto"] else "") + " WHERE id = ?", (vecino["orden"], pub["id"]))
            _fijar_orden(conn, pub["session_id"], pub["clip_id"])
            conn.execute("UPDATE publicaciones SET orden = ? WHERE id = ?", (pub["orden"], vecino["id"]))
            registrar_evento(conn, pub["id"], "manual", f"movido hacia {direccion} en la cola")
    return obtener(conn, pub_id)


def reintentar(conn: sqlite3.Connection, pub_id: int) -> dict:
    """error / sin_confirmar / cancelado → al frente de la cola, con los intentos en cero."""
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        if pub["estado"] not in ("error", "sin_confirmar", "cancelado"):
            raise TransicionInvalida(f"No se reintenta una publicación en estado {pub['estado']}")
        remoto = {} if pub["remoto_pendiente"] else _SIN_REMOTO   # CLIP-108: ver encolar()
        _cambiar(conn, pub, "en_cola", "reintento manual desde el panel", **remoto,
                 orden=_orden_al_frente(conn, pub["nicho"], pub["plataforma"]), intentos=0, slot=None, publish_id=None,
                 sesion_subida=None, subida_completa=0, error_codigo=None, error_mensaje=None, proceso_pid=None,
                 proceso_inicio=None)
    return obtener(conn, pub_id)


def marcar_recibido(conn: sqlite3.Connection, pub_id: int) -> dict:
    """sin_confirmar → en_bandeja, cuando el usuario verificó en la app que el borrador llegó."""
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        if pub["estado"] != "sin_confirmar":
            raise TransicionInvalida("Solo se marca como recibido algo sin confirmar")
        _cambiar(conn, pub, "en_bandeja", "marcado a mano: el borrador está en la bandeja",
                 confirmada_en=iso(ahora()))
    return obtener(conn, pub_id)


# ── Usadas por el motor ──────────────────────────────────────

def reclamar(conn: sqlite3.Connection, pub_id: int, slot: str | None, inicio_proceso: str) -> bool:
    """
    Toma la publicación para enviarla, ocupando `slot`. False si otro proceso ganó
    (ya no está en_cola, o el slot ya está ocupado: índice único parcial).
    """
    try:
        with db.transaccion(conn):
            pub = obtener(conn, pub_id)
            if pub["estado"] != "en_cola":
                return False
            _cambiar(conn, pub, "enviando", f"enviando (horario {slot})" if slot else "enviando (envío de prueba)",
                     slot=slot, enviada_en=iso(ahora()), intentos=pub["intentos"] + 1,
                     publish_id=None, sesion_subida=None, subida_completa=0,
                     proceso_pid=os.getpid(), proceso_inicio=inicio_proceso,
                     error_codigo=None, error_mensaje=None)
            return True
    except sqlite3.IntegrityError:
        return False


def guardar_publish_id(conn: sqlite3.Connection, pub_id: int, publish_id: str) -> None:
    conn.execute("UPDATE publicaciones SET publish_id = ?, actualizada_en = ? WHERE id = ?",
                 (publish_id, iso(ahora()), pub_id))


def guardar_sesion_subida(conn: sqlite3.Connection, pub_id: int, url: str) -> None:
    conn.execute("UPDATE publicaciones SET sesion_subida = ?, actualizada_en = ? WHERE id = ?",
                 (url, iso(ahora()), pub_id))


def marcar_subida_completa(conn: sqlite3.Connection, pub_id: int) -> None:
    conn.execute("UPDATE publicaciones SET subida_completa = 1, actualizada_en = ? WHERE id = ?",
                 (iso(ahora()), pub_id))


def resolver(conn: sqlite3.Connection, pub_id: int, resultado: str, mensaje: str,
             codigo: str | None = None, detalle: dict | None = None) -> dict:
    """
    Cierra un envío. `resultado`:
      en_bandeja    → éxito.
      reintentable  → vuelve a la cola (mismo lugar) o error si se agotaron los intentos.
      devolver      → vuelve a la cola sin gastar intento (problema de la cuenta, no del clip).
      error         → error definitivo.
      sin_confirmar → no se sabe si llegó.
    """
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        comunes = {"proceso_pid": None, "proceso_inicio": None}
        if resultado == "en_bandeja":
            _cambiar(conn, pub, "en_bandeja", mensaje, detalle, confirmada_en=iso(ahora()), **comunes)
        elif resultado == "sin_confirmar":
            _cambiar(conn, pub, "sin_confirmar", mensaje, detalle,
                     error_codigo=codigo, error_mensaje=mensaje, **comunes)
        elif resultado == "error" or (resultado == "reintentable" and pub["intentos"] >= MAX_INTENTOS):
            texto = mensaje if resultado == "error" else f"{mensaje} (se agotaron los {MAX_INTENTOS} intentos)"
            _cambiar(conn, pub, "error", texto, detalle, slot=None, error_codigo=codigo,
                     error_mensaje=texto, **comunes)
        elif resultado in ("reintentable", "devolver"):
            intentos = pub["intentos"] if resultado == "reintentable" else max(pub["intentos"] - 1, 0)
            _cambiar(conn, pub, "en_cola", mensaje, detalle, slot=None, publish_id=None, sesion_subida=None,
                     subida_completa=0,
                     intentos=intentos,
                     error_codigo=codigo, error_mensaje=mensaje, **comunes)
        else:
            raise ValueError(f"resultado desconocido: {resultado}")
    return obtener(conn, pub_id)


# ── CLIP-108: publicación delegada (las usa delegada.py) ──────

def pendientes_remotos(conn: sqlite3.Connection) -> list[dict]:
    """Publicaciones que pueden tener un encargo vivo en el remoto."""
    return [dict(f) for f in conn.execute(
        "SELECT * FROM publicaciones WHERE remoto_pendiente = 1 ORDER BY id").fetchall()]


def en_fila(conn: sqlite3.Connection, nicho: str, plataforma: str) -> list[dict]:
    """La cola de una cuenta en orden: lo que espera (en_cola) y lo ya encargado al remoto."""
    return [dict(f) for f in conn.execute(
        "SELECT * FROM publicaciones WHERE plataforma = ? AND nicho = ? AND estado IN ('en_cola', 'encargada') "
        "ORDER BY orden", (plataforma, nicho)).fetchall()]


def cancelar(conn: sqlite3.Connection, pub_id: int, motivo: str) -> dict:
    """Saca de la cola algo que espera (en_cola o encargada). Si tenía encargo, sigue
    remoto_pendiente hasta que el remoto confirme la cancelación (delegada.cancelar_sobrantes)."""
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        if pub["estado"] in EN_FILA:
            _cambiar(conn, pub, "cancelado", motivo)
    return obtener(conn, pub_id)


def reservar_remoto(conn: sqlite3.Connection, pub_id: int, remoto_id: str) -> dict:
    """Anota el id ANTES de pedirle nada al remoto: si el proceso se corta, el próximo intento
    reutiliza el mismo id (el remoto lo trata como el mismo encargo) y nunca se duplica."""
    conn.execute("UPDATE publicaciones SET remoto_id = ?, remoto_pendiente = 1, actualizada_en = ? WHERE id = ?",
                 (remoto_id, iso(ahora()), pub_id))
    return obtener(conn, pub_id)


def marcar_encargada(conn: sqlite3.Connection, pub_id: int, version: int, hora: str, slot: str) -> dict:
    """en_cola → encargada (o reprogramación de una encargada) con la hora que aceptó el remoto."""
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        detalle = {"remoto_id": pub["remoto_id"], "version": version, "hora": hora}
        if pub["estado"] == "encargada":
            conn.execute("UPDATE publicaciones SET remoto_version = ?, remoto_hora = ?, slot = ?, actualizada_en = ? "
                         "WHERE id = ?", (version, hora, slot, iso(ahora()), pub_id))
            registrar_evento(conn, pub_id, "remoto", f"encargo reprogramado: sale a las {hora[11:16]}", detalle)
        else:
            _cambiar(conn, pub, "encargada", f"encargado al servicio remoto: sale a las {hora[11:16]}", detalle,
                     remoto_version=version, remoto_hora=hora, slot=slot)
    return obtener(conn, pub_id)


def liberar_remoto(conn: sqlite3.Connection, pub_id: int, mensaje: str) -> dict:
    """El remoto confirmó que el encargo ya no existe (cancelado): lo encargado vuelve a la cola local."""
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        if pub["estado"] == "encargada":
            _cambiar(conn, pub, "en_cola", mensaje, slot=None, **_SIN_REMOTO)
        else:
            conn.execute("UPDATE publicaciones SET remoto_id = NULL, remoto_version = NULL, remoto_hora = NULL, "
                         "remoto_pendiente = 0, actualizada_en = ? WHERE id = ?", (iso(ahora()), pub_id))
            registrar_evento(conn, pub_id, "remoto", mensaje)
    return obtener(conn, pub_id)


def resolver_remoto(conn: sqlite3.Connection, pub_id: int, resultado: str, mensaje: str, *,
                    codigo: str | None = None, publish_id: str | None = None, enviada_en: str | None = None,
                    confirmada_en: str | None = None, detalle: dict | None = None) -> dict:
    """
    Aplica el resultado final de un encargo (lo que trajo el remoto). Se aplica aunque el clip
    ya figure cancelado: si el remoto lo publicó antes de poder cancelarlo, queda a la vista.
      en_bandeja | sin_confirmar | error → igual que un envío local
      reintentable → vuelve a la cola (gasta un intento; error si se agotaron)
      devolver     → vuelve a la cola sin gastar intento (problema de la cuenta)
    """
    with db.transaccion(conn):
        pub = obtener(conn, pub_id)
        mensaje = f"(remoto) {mensaje}"
        base: dict = {"remoto_pendiente": 0}
        if enviada_en:
            base["enviada_en"] = enviada_en
        if publish_id:
            base["publish_id"] = publish_id
        if resultado in ("en_bandeja", "sin_confirmar", "error"):
            if resultado == "en_bandeja":
                campos = {**base, "confirmada_en": confirmada_en or iso(ahora())}
            else:
                campos = {**base, "error_codigo": codigo, "error_mensaje": mensaje}
                if resultado == "error":
                    campos["slot"] = None
            try:
                with _Punto(conn):
                    _cambiar(conn, pub, resultado, mensaje, detalle, **campos)
            except sqlite3.IntegrityError:   # su horario ya lo ocupa otro envío (vuelta a local a mitad)
                _cambiar(conn, pub, resultado, mensaje, detalle, **{**campos, "slot": None})
        elif resultado in ("reintentable", "devolver"):
            if pub["estado"] not in EN_FILA:   # ya no está en la cola (p. ej. cancelado): solo se cierra el encargo
                conn.execute("UPDATE publicaciones SET remoto_pendiente = 0, actualizada_en = ? WHERE id = ?",
                             (iso(ahora()), pub_id))
                registrar_evento(conn, pub_id, "remoto", f"{mensaje} — el clip ya no estaba en la cola", detalle)
            else:
                intentos = pub["intentos"] + (1 if resultado == "reintentable" else 0)
                if intentos >= MAX_INTENTOS:
                    texto = f"{mensaje} (se agotaron los {MAX_INTENTOS} intentos)"
                    _cambiar(conn, pub, "error", texto, detalle, slot=None, intentos=intentos, error_codigo=codigo,
                             error_mensaje=texto, **_SIN_REMOTO)
                else:
                    _cambiar(conn, pub, "en_cola", mensaje, detalle, slot=None, intentos=intentos,
                             error_codigo=codigo, error_mensaje=mensaje, **_SIN_REMOTO)
        else:
            raise ValueError(f"resultado remoto desconocido: {resultado}")
    return obtener(conn, pub_id)


class _Punto:
    """SAVEPOINT: deshace solo el intento que chocó con el índice único, no toda la transacción."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("SAVEPOINT intento")

    def __exit__(self, tipo, *_):
        if tipo is not None:
            self.conn.execute("ROLLBACK TO intento")
        self.conn.execute("RELEASE intento")
        return False
