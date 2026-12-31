"""
remoto_simulado.py — Servicio remoto de publicación simulado, dentro de esta PC (CLIP-108).

Cumple el contrato de remoto.py para probar la publicación delegada sin nube: guarda los
encargos en su propia tabla (remoto_simulado) y, cuando les llega la hora, los "publica" con
el publicador simulado (respeta PUBLICACION_SIMULAR_FALLA). Imita al remoto real: el disparo a
la hora lo hace procesar_vencidos(), que el sincronizador llama en cada revisión (en AWS lo
hará el programador de eventos). Solo sirve para cuentas simuladas: nunca publica de verdad.
"""

import json

from app.publicacion import db
from app.publicacion.base import PAUSAR, RECONECTAR, REINTENTABLE, SIN_CONFIRMAR, ErrorEnvio
from app.publicacion.horarios import ahora, iso
from app.publicacion.remoto import (
    CANCELADO, ENVIANDO, PROGRAMADO, TERMINADO, Encargo, EncargoNoModificable, EstadoEncargo,
)
from app.publicacion.simulado import PublicadorSimulado
from core.config_local import ruta_guardada

_TABLA = """
CREATE TABLE IF NOT EXISTS remoto_simulado (
    id        TEXT PRIMARY KEY,
    version   INTEGER NOT NULL,
    hora      TEXT NOT NULL,
    datos     TEXT NOT NULL,     -- el encargo (JSON)
    estado    TEXT NOT NULL,     -- programado | enviando | terminado | cancelado
    resultado TEXT               -- JSON del resultado cuando terminó
)
"""

_TIPO_A_RESULTADO = {REINTENTABLE: ("reintentable", None), RECONECTAR: ("devolver", "reconectar"),
                     PAUSAR: ("devolver", "pausar"), SIN_CONFIRMAR: ("sin_confirmar", None)}


class EjecutorSimulado:
    nombre = "simulado"
    solo_cuentas_simuladas = True

    def _conn(self):
        conn = db.conectar()
        conn.execute(_TABLA)
        return conn

    def encargar(self, encargo: Encargo) -> None:
        conn = self._conn()
        try:
            with db.transaccion(conn):
                fila = conn.execute("SELECT * FROM remoto_simulado WHERE id = ?", (encargo.id,)).fetchone()
                datos = json.dumps(encargo.__dict__, ensure_ascii=False)
                if fila is None:
                    conn.execute("INSERT INTO remoto_simulado (id, version, hora, datos, estado) VALUES (?,?,?,?,?)",
                                 (encargo.id, encargo.version, encargo.hora, datos, PROGRAMADO))
                elif fila["estado"] not in (PROGRAMADO, CANCELADO):
                    raise EncargoNoModificable(f"el encargo {encargo.id} ya salió ({fila['estado']})")
                elif encargo.version > fila["version"] or fila["estado"] == CANCELADO:
                    conn.execute("UPDATE remoto_simulado SET version = ?, hora = ?, datos = ?, estado = ? WHERE id = ?",
                                 (max(encargo.version, fila["version"]), encargo.hora, datos, PROGRAMADO,
                                  encargo.id))
        finally:
            conn.close()

    def cancelar(self, encargo_id: str) -> bool:
        conn = self._conn()
        try:
            with db.transaccion(conn):
                fila = conn.execute("SELECT estado FROM remoto_simulado WHERE id = ?", (encargo_id,)).fetchone()
                if fila is None or fila["estado"] == CANCELADO:
                    return True
                if fila["estado"] != PROGRAMADO:
                    return False
                conn.execute("UPDATE remoto_simulado SET estado = ? WHERE id = ?", (CANCELADO, encargo_id))
                return True
        finally:
            conn.close()

    def consultar(self, ids: list[str]) -> dict[str, EstadoEncargo]:
        if not ids:
            return {}
        conn = self._conn()
        try:
            marcas = ",".join("?" * len(ids))
            filas = conn.execute(f"SELECT * FROM remoto_simulado WHERE id IN ({marcas})", ids).fetchall()
        finally:
            conn.close()
        estados = {}
        for f in filas:
            res = json.loads(f["resultado"]) if f["resultado"] else {}
            estados[f["id"]] = EstadoEncargo(id=f["id"], estado=f["estado"], version=f["version"], **res)
        return estados

    # ── Lo que en AWS hace el programador: disparar cada encargo a su hora ──

    def procesar_vencidos(self, momento=None) -> int:
        momento = momento or ahora()
        conn = self._conn()
        try:
            vencidos = [dict(f) for f in conn.execute(
                "SELECT * FROM remoto_simulado WHERE estado = ? AND hora <= ? ORDER BY hora",
                (PROGRAMADO, iso(momento))).fetchall()]
            hechos = 0
            for fila in vencidos:
                tomado = conn.execute("UPDATE remoto_simulado SET estado = ? WHERE id = ? AND estado = ?",
                                      (ENVIANDO, fila["id"], PROGRAMADO)).rowcount
                if not tomado:
                    continue
                resultado = self._publicar(json.loads(fila["datos"]))
                conn.execute("UPDATE remoto_simulado SET estado = ?, resultado = ? WHERE id = ?",
                             (TERMINADO, json.dumps(resultado, ensure_ascii=False), fila["id"]))
                hechos += 1
            return hechos
        finally:
            conn.close()

    def _publicar(self, datos: dict) -> dict:
        eventos: list[dict] = []
        res: dict = {"enviada_en": iso(ahora()), "eventos": eventos}

        def registrar(tipo: str, mensaje: str, detalle: dict | None = None) -> None:
            eventos.append({"tipo": tipo, "mensaje": mensaje, "detalle": detalle})

        def on_publish_id(publish_id: str) -> None:
            res["publish_id"] = publish_id

        ruta = ruta_guardada(datos["ruta_video"])
        if not ruta.exists():
            return {**res, "resultado": "error", "codigo": "archivo_no_existe",
                    "mensaje": f"No existe el archivo del clip: {ruta}"}
        try:
            PublicadorSimulado(datos["plataforma"]).enviar(ruta, {}, datos, on_publish_id, registrar)
        except ErrorEnvio as e:
            resultado, cuenta = _TIPO_A_RESULTADO.get(e.tipo, ("error", None))
            return {**res, "resultado": resultado, "codigo": e.codigo, "mensaje": e.mensaje, "cuenta": cuenta}
        return {**res, "resultado": "en_bandeja", "confirmada_en": iso(ahora()),
                "mensaje": "(simulado) publicado por el servicio remoto"}
