"""
delegada.py — Publicación delegada (CLIP-108, spike CLIP-87 opción E): el sincronizador.

Cada cuenta elige quién publica (cuentas.ejecucion): 'local' (esta PC, como siempre) o
'remoto' (un servicio que publica aunque la PC esté apagada). La migración es progresiva:
cuenta por cuenta, y cualquiera vuelve a local con un clic.

La PC sigue decidiendo: la hora de cada clip es la misma estimación de siempre
(horarios.estimar, con horarios, tope diario, separación y regla nocturna). En una cuenta
remota, todo lo que entra a su cola se ENCARGA automáticamente con esa hora (estado
'encargada'); el remoto solo ejecuta "publica esto a esta hora". El plan solo cambia por
acciones en la PC (reordenar, quitar, descartar, horarios, tope), así que con la PC apagada lo
encargado sigue valiendo; con la PC prendida, cada revisión recalcula y reprograma.

Cada revisión (motor.tick → sincronizar):
  1. trae resultados de lo que puede estar vivo en el remoto (remoto_pendiente = 1) y los aplica;
  2. cancela en el remoto lo que ya no debe salir (quitado, descartado, cuenta vuelta a local);
  3. por cada cuenta remota: encarga lo nuevo y reprograma lo que cambió de hora.

Reglas para no duplicar nunca: el id del encargo se anota ANTES de pedírselo al remoto (si algo
se corta, se reintenta con el mismo id); lo que está a menos de una revisión de salir queda
firme (no se reprograma); nada con remoto_pendiente lo envía la PC.
"""

import time
import uuid
from datetime import datetime, timedelta
from typing import Callable

from app.publicacion import cola, cuentas, horarios
from app.publicacion.remoto import (
    CANCELADO, TERMINADO, Ejecutor, Encargo, EncargoNoModificable, RemotoNoDisponible, ejecutor,
)

MARGEN_FIRME = timedelta(minutes=horarios.REVISION_CADA_MIN)
# Encargar algo nuevo puede subir su video (AWS: ~1 min por clip) y el motor espera con su candado.
# Por revisión se encargan clips nuevos solo durante este tiempo (sumando todas las cuentas), lo más
# próximo a salir primero; lo demás sigue 'En cola' y se encarga en las revisiones siguientes. Cada
# cuenta encarga al menos uno por revisión, para que ninguna quede esperando a otra.
PRESUPUESTO_NUEVOS_S = 120
# CLIP-113: PUBLICACION_PRESUPUESTO_ENCARGOS_S (.env / entorno) lo cambia sin reiniciar: segundos por
# revisión; 0 = sin límite (sube toda la cola de una vez); vacío = PRESUPUESTO_NUEVOS_S.
_reloj = time.monotonic


def _presupuesto() -> float | None:
    """Segundos para encargar lo nuevo en esta revisión, o None si no hay límite."""
    from app.publicacion.simulado import _opcion
    valor = _opcion("PUBLICACION_PRESUPUESTO_ENCARGOS_S")
    try:
        segundos = float(valor) if valor else float(PRESUPUESTO_NUEVOS_S)
    except ValueError:
        segundos = float(PRESUPUESTO_NUEVOS_S)
    return None if segundos <= 0 and valor else segundos

# CLIP-112: lo último que dijo el remoto sobre su salud ({"dlq": n}); lo lee el panel (alertas).
salud_remota: dict = {}

Anotar = Callable[[dict, str], None]


class CambioNoPosible(Exception):
    pass


# ── El plan de una cuenta ────────────────────────────────────

def _firme(pub: dict, momento: datetime) -> bool:
    return (pub["estado"] == "encargada" and bool(pub["remoto_hora"])
            and datetime.fromisoformat(pub["remoto_hora"]) <= momento + MARGEN_FIRME)


def plan(conn, cuenta: dict, momento: datetime) -> list[dict]:
    """
    La cola de una cuenta remota con la hora de cada clip: [{"pub", "sale", "slot", "firme"}].
    Lo firme (encargado y a punto de salir) conserva su hora y ocupa su horario; el resto se
    estima con las mismas reglas que el motor local.
    """
    nicho, plataforma = cuenta["nicho"], cuenta["plataforma"]
    fila = cola.en_fila(conn, nicho, plataforma)
    firmes = [p for p in fila if _firme(p, momento)]
    movibles = [p for p in fila if not _firme(p, momento)]

    ocupados = cola.slots_ocupados(conn, nicho, plataforma) | {p["slot"] for p in firmes if p["slot"]}
    horas_firmes = [datetime.fromisoformat(p["remoto_hora"]) for p in firmes]
    ultimo = max([t for t in [cola.ultimo_envio(conn, nicho, plataforma), *horas_firmes] if t], default=None)
    conteo = cola.envios_por_dia(conn, nicho, plataforma)
    for t in horas_firmes:
        conteo[horarios.dia(t)] = conteo.get(horarios.dia(t), 0) + 1
    pausa = (datetime.fromisoformat(cuenta["pausada_hasta"])
             if cuenta["estado"] == "pausada" and cuenta["pausada_hasta"] else None)

    salidas = horarios.estimar(momento, cuenta["horarios"], ocupados, ultimo, len(movibles), pausa,
                               cuenta.get("max_por_dia"), conteo) if movibles else []
    resultado = [{"pub": p, "sale": datetime.fromisoformat(p["remoto_hora"]), "slot": None, "firme": True}
                 for p in firmes]
    resultado += [{"pub": p, "sale": sale, "slot": slot, "firme": False}
                  for p, (sale, slot) in zip(movibles, salidas)]
    return sorted(resultado, key=lambda r: r["sale"])


# ── Sincronización (la llama el motor en cada revisión) ──────

def sincronizar(conn, lista: list[dict], momento: datetime, anotar: Anotar) -> None:
    remotas = [c for c in lista if c.get("ejecucion") == "remoto"]
    token_afuera = [c for c in lista if c.get("ejecucion") != "remoto" and c.get("token_remoto")]
    if not remotas and not token_afuera and not cola.pendientes_remotos(conn):
        return
    ej = ejecutor()
    if ej is None:
        for c in remotas:
            anotar(c, "modo remoto sin servicio configurado (PUBLICACION_REMOTO vacío): no se encarga nada")
        return
    try:
        cancelar_sobrantes(conn, ej, lista)
        if hasattr(ej, "procesar_vencidos"):   # remoto simulado: el "disparo a la hora" ocurre aquí
            ej.procesar_vencidos(momento)
        traer_resultados(conn, ej)
        _actualizar_salud(ej)
        for c in token_afuera:   # CLIP-110/111: volvió a local con algo en curso; ya terminó → el token vuelve
            traer_token(conn, ej, cuentas.obtener(conn, c["id"]))
    except RemotoNoDisponible as e:
        for c in remotas:
            anotar(c, f"servicio remoto no disponible ({e}) — se reintenta en la próxima revisión")
        return
    presupuesto = _presupuesto()
    limite = None if presupuesto is None else _reloj() + presupuesto
    for c in remotas:
        try:
            # releída: traer_resultados() pudo pausarla o pedir reconexión
            cuenta = cuentas.obtener(conn, c["id"])
            if hasattr(ej, "guardar_cuenta") and cuenta.get("access_token") and _plataforma_soportada(ej, cuenta):
                _enviar_token(conn, ej, cuenta)   # CLIP-109: si se reconectó, el remoto recibe el token nuevo
            encargar_cuenta(conn, ej, cuenta, momento, anotar, limite)
        except RemotoNoDisponible as e:
            anotar(c, f"servicio remoto no disponible ({e}) — se reintenta en la próxima revisión")
        except ValueError as e:   # CLIP-110: faltan los secretos de la app en Configuración
            anotar(c, f"modo remoto: no se pudo copiar la cuenta al servicio remoto ({e})")


def _actualizar_salud(ej: Ejecutor) -> None:
    if not hasattr(ej, "salud"):
        return
    try:
        salud_remota.clear()
        salud_remota.update(ej.salud())
    except RemotoNoDisponible:
        pass   # sin dato: el panel no inventa una alerta


def traer_resultados(conn, ej: Ejecutor) -> None:
    pendientes = cola.pendientes_remotos(conn)
    estados = ej.consultar([p["remoto_id"] for p in pendientes if p["remoto_id"]])
    for pub in pendientes:
        est = estados.get(pub["remoto_id"])
        if est is None:
            # El remoto no lo conoce: si estaba en cola, el encargo aún no llegó (se reintenta con el
            # mismo id); si figuraba encargado o cancelado, no hay nada vivo y se libera.
            if pub["estado"] != "en_cola":
                cola.liberar_remoto(conn, pub["id"], "el servicio remoto no tiene este encargo — vuelve a la cola")
            continue
        if est.estado == CANCELADO and pub["estado"] != "en_cola":
            cola.liberar_remoto(conn, pub["id"], "encargo cancelado en el servicio remoto")
        elif est.estado == TERMINADO:
            for ev in est.eventos:
                cola.registrar_evento(conn, pub["id"], ev.get("tipo") or "remoto",
                                      f"(remoto) {ev.get('mensaje', '')}", ev.get("detalle"))
            cuenta = cuentas.por_nicho(conn, pub["nicho"], pub["plataforma"])
            if cuenta and est.cuenta == "reconectar":
                cuentas.requiere_reconexion(conn, cuenta["id"], est.mensaje)
            elif cuenta and est.cuenta == "pausar":
                cuentas.pausar(conn, cuenta["id"], est.mensaje)
            cola.resolver_remoto(conn, pub["id"], est.resultado or "sin_confirmar", est.mensaje,
                                 codigo=est.codigo, publish_id=est.publish_id, enviada_en=est.enviada_en,
                                 confirmada_en=est.confirmada_en)


def cancelar_sobrantes(conn, ej: Ejecutor, lista: list[dict]) -> None:
    """Cancela en el remoto lo que ya no debe salir de ahí: lo quitado o descartado, y lo de
    cuentas que volvieron a local. Si ya salió, su resultado llega por traer_resultados()."""
    remotas = {(c["plataforma"], c["nicho"]) for c in lista if c.get("ejecucion") == "remoto"}
    for pub in cola.pendientes_remotos(conn):
        sigue = pub["estado"] in cola.EN_FILA and (pub["plataforma"], pub["nicho"]) in remotas
        if not sigue and ej.cancelar(pub["remoto_id"]):
            motivo = ("encargo cancelado: la cuenta publica en local — vuelve a la cola"
                      if pub["estado"] in cola.EN_FILA else "encargo cancelado en el servicio remoto")
            cola.liberar_remoto(conn, pub["id"], motivo)


def _encargo(pub: dict, version: int, sale: datetime, slot: datetime) -> Encargo:
    return Encargo(id=pub["remoto_id"], version=version, plataforma=pub["plataforma"], nicho=pub["nicho"],
                   hora=horarios.iso(sale), slot=horarios.clave_slot(slot), ruta_video=pub["ruta_video"],
                   titulo=pub["titulo"], texto=pub["texto"], metadatos=pub["metadatos"])


def encargar_cuenta(conn, ej: Ejecutor, cuenta: dict, momento: datetime, anotar: Anotar,
                    limite: float | None = None) -> None:
    """Encarga lo nuevo y reprograma lo que cambió de hora. Con `limite` (reloj monotónico), pasado
    ese momento ya no encarga clips nuevos (salvo el primero): quedan para la próxima revisión."""
    if ej.solo_cuentas_simuladas and cuenta["modo"] != "simulado":
        anotar(cuenta, f"el servicio remoto '{ej.nombre}' no publica cuentas reales — vuelve la cuenta a local")
        return
    if not _plataforma_soportada(ej, cuenta):
        anotar(cuenta, f"el servicio remoto '{ej.nombre}' aún no publica en {cuenta['plataforma']} — "
                       "vuelve la cuenta a local")
        return
    if cuenta["estado"] == "requiere_reconexion":
        anotar(cuenta, f"modo remoto: cuenta sin enviar (requiere_reconexion): {cuenta['motivo'] or ''}".strip())
        return
    _cancelar_excluidos(conn, ej, cuenta)

    nuevos = reprogramados = postergados = 0
    for item in plan(conn, cuenta, momento):
        if item["firme"]:
            continue
        pub, sale, slot = item["pub"], item["sale"], item["slot"]
        if pub["estado"] == "en_cola":
            if nuevos and limite is not None and _reloj() >= limite:
                postergados += 1
                continue
            if not pub["remoto_id"]:
                pub = cola.reservar_remoto(conn, pub["id"], f"pub{pub['id']}-{uuid.uuid4().hex[:12]}")
            version = (pub["remoto_version"] or 0) + 1
            ej.encargar(_encargo(pub, version, sale, slot))
            cola.marcar_encargada(conn, pub["id"], version, horarios.iso(sale), horarios.clave_slot(slot))
            nuevos += 1
        elif pub["remoto_hora"] != horarios.iso(sale) or pub["slot"] != horarios.clave_slot(slot):
            version = (pub["remoto_version"] or 0) + 1
            try:
                ej.encargar(_encargo(pub, version, sale, slot))
            except EncargoNoModificable:
                continue   # ya salió: su resultado llega en la próxima revisión
            cola.marcar_encargada(conn, pub["id"], version, horarios.iso(sale), horarios.clave_slot(slot))
            reprogramados += 1

    fila = plan(conn, cuenta, momento)
    encargados = [i for i in fila if i["pub"]["estado"] == "encargada"]
    partes = [f"{len(encargados)} encargado(s) al servicio remoto"]
    if nuevos or reprogramados:
        partes.append(f"{nuevos} nuevo(s), {reprogramados} reprogramado(s)")
    if postergados:
        partes.append(f"{postergados} por encargar en las próximas revisiones")
    if encargados:
        partes.append(f"el próximo sale a las {encargados[0]['sale'].astimezone(horarios.ZONA).strftime('%H:%M')}")
    anotar(cuenta, "modo remoto: " + "; ".join(partes))


def falta(conn, momento: datetime) -> bool:
    """CLIP-180: ¿AWS todavía no sabe algo que se decidió aquí? (un clip sin encargar, otra hora o algo que se quitó)"""
    if any(p["estado"] == "cancelado" for p in cola.pendientes_remotos(conn)):
        return True
    return any(i["pub"]["estado"] == "en_cola" or i["pub"]["remoto_hora"] != horarios.iso(i["sale"])
               or i["pub"]["slot"] != horarios.clave_slot(i["slot"])
               for c in cuentas.listar(conn) if c.get("ejecucion") == "remoto" and c["estado"] != "requiere_reconexion"
               for i in plan(conn, c, momento) if not i["firme"])


def _cancelar_excluidos(conn, ej: Ejecutor, cuenta: dict) -> None:
    """R-01: lo que pidió retiro después de aprobarse no sale tampoco desde el remoto."""
    from core import exclusion
    for pub in cola.en_fila(conn, cuenta["nicho"], cuenta["plataforma"]):
        motivo = exclusion.motivo_fuente(cola.fuente_de(pub))
        if motivo:
            cola.cancelar(conn, pub["id"], f"excluido (R-01): {motivo}")
            if pub["remoto_pendiente"] and ej.cancelar(pub["remoto_id"]):
                cola.liberar_remoto(conn, pub["id"], "encargo cancelado en el servicio remoto")


# ── Cambio de modo de una cuenta ─────────────────────────────

def cambiar_ejecucion(conn, cuenta_id: int, valor: str) -> dict:
    """Pasa una cuenta a 'remoto' o la devuelve a 'local'. Al volver, cancela en el remoto lo
    encargado y lo devuelve a la cola local; lo que ya salió termina en el remoto y su resultado
    se aplica igual (nada con remoto_pendiente lo envía la PC)."""
    cuenta = cuentas.obtener(conn, cuenta_id)
    ej = ejecutor()
    if valor == "remoto":
        if ej is None:
            raise CambioNoPosible("No hay servicio remoto configurado (PUBLICACION_REMOTO en Configuración)")
        if ej.solo_cuentas_simuladas and cuenta["modo"] != "simulado":
            raise CambioNoPosible(f"El servicio remoto '{ej.nombre}' es de prueba: solo acepta cuentas simuladas")
        if not _plataforma_soportada(ej, cuenta):
            raise CambioNoPosible(f"El servicio remoto '{ej.nombre}' aún no publica en {cuenta['plataforma']}")
        if hasattr(ej, "guardar_cuenta"):
            if not cuenta.get("access_token"):
                raise CambioNoPosible("La cuenta no está conectada: conéctala antes de pasarla a remoto")
            try:
                _enviar_token(conn, ej, cuenta)
            except ValueError as e:   # faltan los secretos de la app en Configuración
                raise CambioNoPosible(str(e)) from e
            except RemotoNoDisponible as e:
                raise CambioNoPosible(f"No se pudo hablar con el servicio remoto: {e}") from e
    nueva = cuentas.cambiar_ejecucion(conn, cuenta_id, valor)
    if valor == "local" and ej is not None:
        try:
            cancelar_sobrantes(conn, ej, cuentas.listar(conn))
            # CLIP-110/111: el token vuelve a la PC si ya no queda nada de la cuenta allá; si queda algo en
            # curso, lo necesita, y vuelve en la revisión en que eso termine (sincronizar).
            traer_token(conn, ej, cuentas.obtener(conn, cuenta_id))
        except RemotoNoDisponible:
            pass   # el motor lo reintenta en cada revisión
    return nueva


def _enviar_token(conn, ej: Ejecutor, cuenta: dict) -> None:
    """CLIP-110: secretos de la app (para renovar) + token de la cuenta; desde aquí el token es del remoto."""
    if hasattr(ej, "guardar_app"):
        ej.guardar_app(cuenta["plataforma"])
    ej.guardar_cuenta(cuenta)
    if not cuenta.get("token_remoto"):
        cuentas.marcar_token_remoto(conn, cuenta["id"], True)


def traer_token(conn, ej: Ejecutor, cuenta: dict) -> None:
    """CLIP-110/111: si la cuenta ya no tiene nada vivo en el remoto, trae su token vigente (el remoto pudo
    renovarlo) y lo borra de allá. La PC vuelve a ser la dueña del token."""
    if cuenta.get("ejecucion") == "remoto":
        return
    vivos = [p for p in cola.pendientes_remotos(conn)
             if (p["plataforma"], p["nicho"]) == (cuenta["plataforma"], cuenta["nicho"])]
    if vivos:
        return
    if hasattr(ej, "devolver_cuenta"):
        datos = ej.devolver_cuenta(cuenta)
        if datos and datos.get("access_token"):
            cuentas.guardar_tokens(conn, cuenta["id"], datos)
    elif hasattr(ej, "borrar_cuenta"):
        ej.borrar_cuenta(cuenta)
    if cuenta.get("token_remoto"):
        cuentas.marcar_token_remoto(conn, cuenta["id"], False)


def _plataforma_soportada(ej: Ejecutor, cuenta: dict) -> bool:
    plataformas = getattr(ej, "plataformas", None)
    return plataformas is None or cuenta["plataforma"] in plataformas
