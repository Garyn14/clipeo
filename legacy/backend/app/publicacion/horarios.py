"""
horarios.py — Cuándo toca enviar. Regla pura: sin base de datos ni red, testeable con
fechas fijas.

En cada revisión, por cuenta:
  1. slot = último horario que ya pasó (puede ser el de las 20:00 de ayer).
  2. Ese slot está vigente hasta el siguiente horario o hasta la primera hora de noche
     (22:00–07:59) que no esté marcada, lo que llegue antes: de día un horario atrasado
     se cubre más tarde; de noche solo se publica en las horas marcadas (CLIP-100: las
     24 horas son elegibles). Fuera de esa ventana no se hace nada: los horarios
     perdidos (PC apagada) no se recuperan, la cola solo se corre.
  3. Si el slot ya está ocupado por una publicación → nada.
  4. Si no pasaron SEPARACION_MINIMA desde la revisión del último envío → esperar (si la
     ventana todavía da, una revisión siguiente lo envía).
  5. Si la cuenta tiene tope diario (CLIP-102, `max_por_dia`) y ese día calendario (hora de
     Lima) ya salieron N envíos —por horario o a mano— → nada hasta el día siguiente.
  6. Si no, se envía el primero de la cola cubriendo ese slot.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("America/Lima")

HORARIOS_DEFAULT = "8,12,16,20"
NOCHE_DESDE_HORA = 22               # de noche (22:00–07:59) solo se envía en horas marcadas:
NOCHE_HASTA_HORA = 8                # un horario atrasado no se arrastra a la madrugada
SEPARACION_MINIMA = timedelta(hours=2)
REVISION_CADA_MIN = 10              # el motor revisa alineado al reloj: xx:00, xx:10, xx:20...


@dataclass
class Decision:
    enviar: bool
    slot: datetime | None
    motivo: str


def ahora() -> datetime:
    return datetime.now(ZONA)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds") if dt else None


def clave_slot(slot: datetime) -> str:
    return slot.isoformat(timespec="minutes")


def parsear_horarios(texto: str) -> list[int]:
    horas = sorted({int(h) for h in texto.split(",") if h.strip()})
    if not horas or any(h < 0 or h > 23 for h in horas):
        raise ValueError(f"Horarios inválidos: {texto!r} (horas enteras de 0 a 23)")
    return horas


def _slots_alrededor(momento: datetime, horas: list[int]) -> list[datetime]:
    """Horarios de ayer, hoy y mañana, en orden."""
    base = momento.astimezone(ZONA).replace(minute=0, second=0, microsecond=0)
    return [
        (base + timedelta(days=d)).replace(hour=h)
        for d in (-1, 0, 1)
        for h in horas
    ]


def ultimo_slot(momento: datetime, horas: list[int]) -> datetime:
    return [s for s in _slots_alrededor(momento, horas) if s <= momento][-1]


def proximo_slot(momento: datetime, horas: list[int]) -> datetime:
    return [s for s in _slots_alrededor(momento, horas) if s > momento][0]


def dia(dt: datetime) -> str:
    """Día calendario en hora de Lima (clave del conteo del tope diario)."""
    return dt.astimezone(ZONA).date().isoformat()


def tope_alcanzado(momento: datetime, max_por_dia: int | None, envios_por_dia: dict[str, int] | None) -> bool:
    return bool(max_por_dia) and (envios_por_dia or {}).get(dia(momento), 0) >= max_por_dia


def dias_de_cola(en_espera: int, horas: list[int] | None, max_por_dia: int | None) -> float | None:
    """CLIP-114: cuántos días alcanza la cola. Por día salen como mucho tantos clips como horarios, y nunca más
    que el tope diario (CLIP-102). Sin horarios no se puede estimar (None)."""
    if not horas:
        return None
    por_dia = min(len(horas), max_por_dia) if max_por_dia else len(horas)
    return round(en_espera / por_dia, 1)


def es_noche(hora: int) -> bool:
    return hora >= NOCHE_DESDE_HORA or hora < NOCHE_HASTA_HORA


def fin_ventana(slot: datetime, horas: list[int]) -> datetime:
    """Hasta el siguiente horario o la primera hora de noche no marcada, lo que llegue antes."""
    siguiente = proximo_slot(slot, horas)
    hora = slot + timedelta(hours=1)
    while hora < siguiente:
        if es_noche(hora.hour):          # entre dos horarios ninguna hora está marcada
            return hora
        hora += timedelta(hours=1)
    return siguiente


def _hhmm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def decidir(
    momento: datetime,
    horarios: str,
    slots_ocupados: set[str],
    ultimo_envio: datetime | None,
    hay_cola: bool,
    max_por_dia: int | None = None,
    envios_por_dia: dict[str, int] | None = None,
) -> Decision:
    horas = parsear_horarios(horarios)
    slot = ultimo_slot(momento, horas)

    if momento >= fin_ventana(slot, horas):
        prox = proximo_slot(momento, horas)
        if es_noche(momento.hour):
            return Decision(False, None, f"horario de silencio — próximo envío a las {_hhmm(prox)}")
        return Decision(False, None, f"el horario de las {_hhmm(slot)} ya pasó sin envío — próximo a las {_hhmm(prox)}")

    if clave_slot(slot) in slots_ocupados:
        return Decision(False, None, f"horario de las {_hhmm(slot)} ya cubierto")

    if not hay_cola:
        return Decision(False, None, f"toca el horario de las {_hhmm(slot)} pero la cola está vacía")

    if tope_alcanzado(momento, max_por_dia, envios_por_dia):
        return Decision(False, None, f"tope diario alcanzado ({max_por_dia} al día) — "
                                     f"el horario de las {_hhmm(slot)} no se usa; sigue mañana")

    if ultimo_envio is not None and momento < habilitado_desde(ultimo_envio):
        return Decision(
            False, None,
            f"horario de las {_hhmm(slot)} pendiente: el último envío fue a las {_hhmm(ultimo_envio)}, "
            f"sale en la revisión de las {_hhmm(revision_desde(habilitado_desde(ultimo_envio)))}",
        )

    return Decision(True, slot, f"toca el horario de las {_hhmm(slot)}")


# ── Revisiones del reloj y estimación ────────────────────────

def _en_grilla(t: datetime) -> bool:
    return t.second == 0 and t.microsecond == 0 and t.minute % REVISION_CADA_MIN == 0


def proxima_revision(momento: datetime) -> datetime:
    """Próxima revisión del reloj estrictamente posterior a `momento`."""
    base = momento.replace(second=0, microsecond=0)
    base -= timedelta(minutes=base.minute % REVISION_CADA_MIN)
    return base + timedelta(minutes=REVISION_CADA_MIN)


def revision_desde(t: datetime) -> datetime:
    """Primera revisión del reloj en `t` o después."""
    return t if _en_grilla(t) else proxima_revision(t)


def piso_grilla(t: datetime) -> datetime:
    """La revisión del reloj en la que cayó `t` (un envío queda registrado segundos después)."""
    base = t.replace(second=0, microsecond=0)
    return base - timedelta(minutes=base.minute % REVISION_CADA_MIN)


def habilitado_desde(ultimo_envio: datetime) -> datetime:
    """Desde cuándo se puede volver a enviar: SEPARACION_MINIMA contada desde la revisión del último envío."""
    return piso_grilla(ultimo_envio) + SEPARACION_MINIMA


def estimar(
    momento: datetime,
    horarios: str,
    slots_ocupados: set[str],
    ultimo_envio: datetime | None,
    n: int,
    disponible_desde: datetime | None = None,
    max_por_dia: int | None = None,
    envios_por_dia: dict[str, int] | None = None,
) -> list[tuple[datetime, datetime]]:
    """
    Para los `n` primeros de la cola, en orden: (hora en que sale, horario que cubre).
    Simula las mismas reglas que decidir(), con el motor revisando en la grilla del reloj
    (REVISION_CADA_MIN). Supone backend prendido y envíos sin error. Con tope diario, los
    horarios de un día que ya llegó a `max_por_dia` envíos se saltan.
    """
    horas = parsear_horarios(horarios)
    ocupados = set(slots_ocupados)
    conteo = dict(envios_por_dia or {})
    resultado: list[tuple[datetime, datetime]] = []
    slot = ultimo_slot(momento, horas)
    for _ in range(len(horas) * 400):          # tope de seguridad (~400 días)
        if len(resultado) >= n:
            break
        fin = fin_ventana(slot, horas)
        if clave_slot(slot) not in ocupados:
            candidato = max(t for t in (slot, momento, disponible_desde,
                                        habilitado_desde(ultimo_envio) if ultimo_envio else None) if t)
            sale = revision_desde(candidato)
            if sale < fin and not tope_alcanzado(sale, max_por_dia, conteo):
                resultado.append((sale, slot))
                ocupados.add(clave_slot(slot))
                conteo[dia(sale)] = conteo.get(dia(sale), 0) + 1
                ultimo_envio = sale
        slot = proximo_slot(slot, horas)
    return resultado
