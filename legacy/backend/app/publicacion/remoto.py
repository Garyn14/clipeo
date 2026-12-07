"""
remoto.py — Contrato del servicio remoto de publicación (CLIP-108, publicación delegada).

La PC decide (cola, horarios, tope) y el remoto solo ejecuta "publica este clip en esta
cuenta a esta hora" (ver docs/spikes/CLIP-87.md, opción E). El contrato es el mismo para
cualquier implementación: el remoto simulado de este repo (remoto_simulado.py) y, desde la
etapa 2 (CLIP-109), el servicio en AWS.

  encargar(encargo)  crea el encargo o lo reprograma (misma id, versión mayor). Idempotente:
                     repetir la misma versión no hace nada. EncargoNoModificable si ya salió.
  cancelar(id)       True si el encargo ya no existe o quedó cancelado; False si ya salió
                     (en curso o terminado): su resultado llega por consultar().
  consultar(ids)     estado de cada encargo; los que el remoto no conoce no aparecen.

Qué ejecutor se usa lo dice PUBLICACION_REMOTO (.env / Configuración): vacío = ninguno
(ninguna cuenta puede pasar a remoto), "simulado" = remoto simulado dentro de esta PC,
"aws" = servicio en AWS (remoto_aws.py, CLIP-109; por ahora solo Facebook).
"""

from dataclasses import dataclass, field
from typing import Protocol

# Estado del encargo del lado del remoto
PROGRAMADO = "programado"
ENVIANDO = "enviando"
TERMINADO = "terminado"
CANCELADO = "cancelado"

# Resultado de un encargo terminado (se aplica con cola.resolver_remoto)
RESULTADOS = ("en_bandeja", "sin_confirmar", "error", "reintentable", "devolver")


class EncargoNoModificable(Exception):
    """El encargo ya salió (en curso o terminado): no se puede reprogramar."""


class RemotoNoDisponible(Exception):
    """No se pudo hablar con el remoto (red, credenciales): se reintenta en la próxima revisión."""


@dataclass
class Encargo:
    id: str
    version: int
    plataforma: str
    nicho: str
    hora: str                    # ISO con zona de Lima: cuándo publicar
    slot: str                    # horario que cubre (clave_slot)
    ruta_video: str
    titulo: str | None = None
    texto: str | None = None
    metadatos: str | None = None  # JSON tal cual está en la cola


@dataclass
class EstadoEncargo:
    id: str
    estado: str                    # programado | enviando | terminado | cancelado
    version: int = 1
    resultado: str | None = None   # si terminado: uno de RESULTADOS
    mensaje: str = ""
    codigo: str | None = None
    publish_id: str | None = None
    enviada_en: str | None = None
    confirmada_en: str | None = None
    cuenta: str | None = None      # acción sobre la cuenta: "reconectar" | "pausar"
    eventos: list[dict] = field(default_factory=list)   # [{"tipo", "mensaje", "detalle"}]


class Ejecutor(Protocol):
    nombre: str
    solo_cuentas_simuladas: bool   # el simulado no publica de verdad: nunca para cuentas reales

    def encargar(self, encargo: Encargo) -> None: ...

    def cancelar(self, encargo_id: str) -> bool: ...

    def consultar(self, ids: list[str]) -> dict[str, EstadoEncargo]: ...


_aws = None


def ejecutor() -> Ejecutor | None:
    """El ejecutor configurado en PUBLICACION_REMOTO, o None."""
    global _aws
    from app.publicacion.simulado import _opcion
    valor = _opcion("PUBLICACION_REMOTO").lower()
    if valor == "simulado":
        from app.publicacion.remoto_simulado import EjecutorSimulado
        return EjecutorSimulado()
    if valor == "aws":   # CLIP-109: uno solo por proceso (guarda la sesión de AWS y qué tokens ya subió)
        if _aws is None:
            from app.publicacion.remoto_aws import EjecutorAws
            _aws = EjecutorAws()
        return _aws
    return None
