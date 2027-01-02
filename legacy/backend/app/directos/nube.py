"""
nube.py — CLIP-156: la mitad de la PC de la grabación de directos en AWS.

- **Quién graba** (`DIRECTOS_GRABAR_EN`): `auto` (la PC si está prendida; si no, la nube), `pc` o `nube`.
- **Latido** cada LATIDO_S: le dice a AWS que la PC está prendida, qué cuentas vigilar y con qué límites.
- **Descarga:** los directos que grabó la nube se bajan a `<stream_data>/_nube/<captura>/`, se unen (captura/unir_flv.py)
  y quedan como cualquier captura, con `origen: "nube"`. Recién cuando la carpeta final está completa y comprobada se
  borra la copia de AWS. Si el directo cambió de resolución, el trozo se convierte a una sola (CLIP-161); si no, se copia
  tal cual. No se procesan solos: el operador elige cuáles desde el panel (`procesar.flag`).

Va en dos hilos propios: una descarga larga no puede frenar el latido (AWS creería que la PC se apagó) ni la vigilancia.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import requests

from app.directos import nube_maquina
from app.paths import STREAM_DATA
from captura import directos, unir_flv

LATIDO_S = 120
CONSULTA_S = 600          # listar S3 cuesta: basta con mirar cada 10 min
CARPETA_TEMPORAL = "_nube"
FLAG_PROCESAR = "procesar.flag"
MODOS = ("auto", "pc", "nube")
# clave en .env, valor por defecto, máximo
LIMITES = {"dia_h": ("DIRECTOS_NUBE_DIA_H", 2.0, 24.0), "mes_h": ("DIRECTOS_NUBE_MES_H", 20.0, 744.0),
           "total_h": ("DIRECTOS_NUBE_TOTAL_H", 150.0, 744.0), "total_gb": ("DIRECTOS_NUBE_TOTAL_GB", 80.0, 1000.0)}

_detener = threading.Event()
_despertar = threading.Event()   # adelanta el latido cuando cambia la configuración
_hilos: list[threading.Thread] = []
_candado_descarga = threading.Lock()
_estado: dict = {"consultado": None, "error": None, "capturas": [], "activas": [], "consumo": None,
                 "descargando": None, "uniendo": False, "errores": {}}


class NubeError(RuntimeError):
    """No se pudo dejar el directo completo en la PC; la copia de AWS sigue ahí y se reintenta."""


# ── Configuración ────────────────────────────────────────────

def _opcion(clave: str, defecto: str = "") -> str:
    from app.publicacion.simulado import _opcion as opcion
    return opcion(clave, defecto)


def disponible() -> bool:
    """La PC tiene la conexión con AWS (la misma condición del aviso de directos, CLIP-118)."""
    if nube_maquina.activa():   # nunca manda el latido: AWS creería que la PC está prendida
        return False
    por_defecto = "1" if _opcion("PUBLICACION_REMOTO") == "aws" else "0"
    return _opcion("DIRECTOS_AVISO_NUBE", por_defecto) == "1"


def configuracion() -> dict:
    modo = _opcion("DIRECTOS_GRABAR_EN", "auto")
    salida = {"modo": modo if modo in MODOS else "auto"}
    for nombre, (clave, defecto, maximo) in LIMITES.items():
        try:
            salida[nombre] = min(max(float(_opcion(clave, str(defecto)).replace(",", ".")), 0.0), maximo)
        except ValueError:
            salida[nombre] = defecto
    return salida


def guardar_configuracion(cambios: dict) -> dict:
    from app.services import env_manager

    valores = {}
    if cambios.get("modo") is not None:
        if cambios["modo"] not in MODOS:
            raise ValueError("Elige Automático, Solo PC o Solo nube")
        valores["DIRECTOS_GRABAR_EN"] = cambios["modo"]
    for nombre, (clave, _, maximo) in LIMITES.items():
        if cambios.get(nombre) is None:
            continue
        numero = float(cambios[nombre])
        if not 0 <= numero <= maximo:
            raise ValueError(f"El límite va de 0 a {maximo:g}")
        valores[clave] = f"{numero:g}"
    for clave, valor in valores.items():
        env_manager.escribir_clave_interna(clave, valor)
    _despertar.set()
    return configuracion()


# ── Latido y consulta ────────────────────────────────────────

def _llamar(accion: str, **datos) -> dict:
    if nube_maquina.activa():   # CLIP-176: la máquina de AWS solo lee
        return nube_maquina.llamar(accion, **datos)
    from app.publicacion import remoto_aws
    return remoto_aws.EjecutorAws()._llamar(accion, **datos)


def latido() -> int:
    from app.publicacion import remoto_aws
    objetivos = [{"nicho": nicho, "plataforma": c["plataforma"], "usuario": c["usuario"]}
                 for nicho, c in directos.cuentas_activas()]
    return remoto_aws.sincronizar_directos(objetivos, config=configuracion())


def consultar() -> dict:
    r = _llamar("directos_nube")
    if not r.get("ok"):   # AWS todavía sin desplegar CLIP-156
        raise NubeError(r.get("mensaje") or "la nube no respondió")
    _estado.update(consultado=datetime.now().isoformat(timespec="seconds"), error=None,
                   capturas=r.get("capturas") or [], activas=r.get("activas") or [], consumo=r.get("consumo"))
    return r


def graba_la_pc(plataforma: str, usuario: str) -> bool:
    """¿Le toca a esta PC grabar esta cuenta, que está en vivo? Ante la duda, sí: es mejor repetir que perder."""
    modo = configuracion()["modo"]
    if modo == "pc" or not disponible():
        return True
    if modo == "nube":
        return False
    try:   # si la nube empezó antes de prender la PC, termina ella
        r = _llamar("directos_nube", capturas=False)
        return f"{plataforma}:{usuario}" not in [*(r.get("activas") or []), *(r.get("ajenas") or [])]
    except Exception as e:  # noqa: BLE001
        print(f"[NUBE] no se pudo preguntar quién graba ({type(e).__name__}): graba la PC", flush=True)
        return True


def estado() -> dict:
    """Para el panel: sin red, lo último que se supo."""
    return {"disponible": disponible(), **configuracion(),
            **{k: _estado[k] for k in ("consultado", "error", "activas", "consumo", "descargando", "uniendo")},
            "pendientes": [{"captura": c["captura"], "nicho": c.get("nicho"), "usuario": c.get("usuario"),
                            "inicio": _hora_local(c.get("inicio")).isoformat(timespec="seconds"),
                            "estado": c.get("estado"), "error": _estado["errores"].get(c["captura"])}
                           for c in _estado["capturas"]]}


# ── Descarga ─────────────────────────────────────────────────

def _bajar(archivo: dict, destino: Path) -> None:
    """Baja un pedazo; si ya está completo (se cortó la vez anterior), no lo repite."""
    if destino.exists() and destino.stat().st_size == archivo["bytes"]:
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".bajando")
    with requests.get(archivo["url"], stream=True, timeout=(15, 120)) as r:
        if r.status_code != 200:
            raise NubeError(f"la descarga respondió HTTP {r.status_code}")
        with open(parcial, "wb") as f:
            for bloque in r.iter_content(1 << 20):
                f.write(bloque)
    if parcial.stat().st_size != archivo["bytes"]:
        raise NubeError("la descarga llegó incompleta")
    os.replace(parcial, destino)


def _juntar_tomas(carpeta: Path, archivos: list[dict]) -> list[Path]:
    """Los pedazos de cada toma, en orden, forman un solo FLV."""
    grupos: dict[str, list[dict]] = {}
    for a in sorted(archivos, key=lambda x: x["nombre"]):
        grupos.setdefault(a["nombre"].split("/")[0], []).append(a)
    tomas = []
    for nombre, pedazos in sorted(grupos.items()):
        ruta = carpeta / f"{nombre}.flv"
        with open(ruta, "wb") as salida:
            for p in pedazos:
                with open(carpeta / "pedazos" / p["nombre"], "rb") as f:
                    shutil.copyfileobj(f, salida, 1 << 20)
        tomas.append(ruta)
    return tomas


def _a_mp4(flv: Path, mp4: Path) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(flv), "-c", "copy", "-movflags", "+faststart",
                        str(mp4)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not mp4.exists():
        raise NubeError(f"ffmpeg no pudo convertir {flv.name}: {(r.stderr or '').strip()[-200:]}")


def _medida(tramo: dict, carpeta: Path) -> tuple[int, int]:
    """(ancho, alto) de un tramo, leídos por ffprobe de un FLV con su configuración y un solo cuadro."""
    ruta = carpeta / "medida.flv"
    ruta.write_bytes(unir_flv.CABECERA + b"".join(
        unir_flv._etiqueta(unir_flv.VIDEO, 0, tramo[k]) for k in ("config", "clave")))
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(ruta)], capture_output=True, text=True)
    ruta.unlink()
    try:
        ancho, alto = (int(x) for x in r.stdout.strip().split(",")[:2])
    except ValueError:
        ancho = alto = 0
    if ancho < 2 or alto < 2:
        raise NubeError("no se pudo leer la resolución de una parte del directo")
    return ancho, alto


def _se_puede_copiar(tramos: list[dict], medidas: dict[bytes, tuple[int, int]]) -> bool:
    """¿Cambió la configuración del video pero no su medida? TikTok lo hace a menudo, y convertirlo entero tarda horas."""
    return (len({medidas[t["config"]] for t in tramos}) == 1
            and all(t["config"][0] & 0x0F == 7 for t in tramos))      # 7 = H.264


def _a_mp4_copiando(flv: Path, mp4: Path) -> None:
    """CLIP-182: un FLV con varias configuraciones de la misma medida → MP4 sin convertir. El paso por MPEG-TS deja en cada
    cuadro clave su configuración: un MP4 solo guarda una en la cabecera, y el resto se vería roto."""
    ts = mp4.with_suffix(".ts")
    try:
        for orden in (["-i", str(flv), "-c", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "mpegts", str(ts)],
                      ["-i", str(ts), "-c", "copy", "-movflags", "+faststart", str(mp4)]):
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", *orden], capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0:
                raise NubeError(f"ffmpeg no pudo unir {flv.name}: {(r.stderr or '').strip()[-200:]}")
    finally:
        ts.unlink(missing_ok=True)


def _a_mp4_parejo(flv: Path, mp4: Path, ancho: int, alto: int) -> None:
    """Un FLV que cambia de resolución por dentro → un MP4 de una sola medida, con barras si cambia la proporción."""
    filtro = (f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease:flags=lanczos,"
              f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(flv), "-vf", filtro, "-fps_mode", "vfr",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-g", "60", "-pix_fmt", "yuv420p",
                        "-c:a", "copy", "-movflags", "+faststart", str(mp4)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       # tarda minutos: que no le quite la PC al pipeline (en otros sistemas no aplica)
                       creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
    if r.returncode != 0 or not mp4.exists():
        raise NubeError(f"ffmpeg no pudo convertir {flv.name}: {(r.stderr or '').strip()[-200:]}")


def _armar(tomas: list[Path], armado: Path, trozo_min: int, inicio: datetime) -> list[dict]:
    """Une las tomas y deja en `armado` los trozos MP4, comprobados. Devuelve su lista para el estado de la captura."""
    trozos = unir_flv.unir(tomas, armado, trozo_min * 60_000)
    if not trozos:
        raise NubeError("los archivos de la nube no tienen video que se pueda leer")
    medidas: dict[bytes, tuple[int, int]] = {}
    lista = []
    for i, t in enumerate(trozos, 1):
        mp4 = armado / f"trozo_{i:03d}.mp4"
        esperado = (t["fin_ms"] - t["inicio_ms"]) / 1000

        def dura_bien() -> bool:
            return abs(_duracion(mp4) - esperado) <= max(3.0, esperado * 0.02)
        if len(t["tramos"]) == 1:
            _a_mp4(t["ruta"], mp4)
        else:
            for x in t["tramos"]:
                if x["config"] not in medidas:
                    medidas[x["config"]] = _medida(x, armado)
            unido = False
            if _se_puede_copiar(t["tramos"], medidas):
                try:
                    _a_mp4_copiando(t["ruta"], mp4)
                    unido = dura_bien()
                except NubeError as e:
                    print(f"[NUBE] {e}; se convierte", flush=True)
            if not unido:
                _a_mp4_parejo(t["ruta"], mp4, *unir_flv.medida_comun(t["tramos"], t["fin_ms"], medidas))
        if not dura_bien():
            raise NubeError(f"{mp4.name} quedó con una duración distinta de la esperada")
        t["ruta"].unlink()
        lista.append({"id": mp4.stem, "archivo": mp4.name,
                      "inicio": (inicio + timedelta(milliseconds=t["inicio_ms"])).isoformat(timespec="seconds"),
                      "fin": (inicio + timedelta(milliseconds=t["fin_ms"])).isoformat(timespec="seconds"),
                      "bytes": mp4.stat().st_size, "estado": "listo", "sesion": None})
    return lista


def rearmar(carpeta: str, papelera: Path) -> dict:
    """CLIP-161: une una captura de la nube que ya se guardó en pedacitos. Los pedacitos van a `papelera`, no se borran."""
    final = STREAM_DATA / Path(carpeta).name
    cap = directos.leer_json(final / directos.ARCHIVO_ESTADO) or {}
    if cap.get("origen") != "nube" or cap.get("estado") == "grabando" or not cap.get("trozos"):
        raise ValueError("Esa captura no es un directo terminado de la nube")
    if (final / FLAG_PROCESAR).exists() or (final / "procesados.json").exists():
        raise ValueError("Esa captura ya se mandó a procesar")
    guardada = papelera / final.name
    if guardada.exists():
        raise ValueError("Esa captura ya se rearmó")
    temporal = STREAM_DATA / CARPETA_TEMPORAL / f"rearmar_{final.name}"
    shutil.rmtree(temporal, ignore_errors=True)
    armado = temporal / "armado"
    armado.mkdir(parents=True)
    tomas = []
    for t in cap["trozos"]:
        tomas.append(temporal / f"{t['id']}.flv")
        _a_mp4(final / t["archivo"], tomas[-1])   # copia sin recodificar: MP4 → FLV
    lista = _armar(tomas, armado, int(cap.get("trozo_min") or directos.TROZO_MIN_DEFECTO),
                   datetime.fromisoformat(cap["inicio"]))
    directos.escribir_json(armado / directos.ARCHIVO_ESTADO, {**cap, "trozos": lista})
    papelera.mkdir(parents=True, exist_ok=True)
    shutil.move(str(final), str(guardada))
    os.replace(armado, final)
    shutil.rmtree(temporal, ignore_errors=True)
    return {"antes": len(cap["trozos"]), "ahora": len(lista)}


def _duracion(ruta: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(ruta)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _hora_local(iso: str | None) -> datetime:
    """AWS trabaja en UTC; las capturas de la PC van en hora local y sin zona."""
    return datetime.fromisoformat(iso).astimezone().replace(tzinfo=None) if iso else datetime.now()


def _trozo_min(nicho: str, plataforma: str, usuario: str) -> int:
    cuenta = next((c for c in directos.leer(nicho)["cuentas"]
                   if (c.get("plataforma"), c.get("usuario")) == (plataforma, usuario)), {})
    return int(cuenta.get("trozo_min") or directos.TROZO_MIN_DEFECTO)


def traer(cap: dict) -> bool:
    """Deja en la PC un directo grabado en la nube y borra la copia de AWS. True si quedó una captura nueva."""
    nombre = cap["captura"]
    if Path(nombre).name != nombre or not nombre.startswith(directos.PREFIJO):
        raise NubeError("nombre de captura inválido")
    final = STREAM_DATA / nombre
    temporal = STREAM_DATA / CARPETA_TEMPORAL / nombre
    if final.exists():
        guardado = directos.leer_json(final / directos.ARCHIVO_ESTADO) or {}
        if guardado.get("origen") != "nube":
            raise NubeError("ya hay otra captura con ese nombre en la PC")
        _borrar_en_aws(nombre)   # quedó completa la vez anterior y solo faltó borrar
        shutil.rmtree(temporal, ignore_errors=True)
        return False
    archivos = _llamar("directo_archivos", captura=nombre).get("archivos") or []
    if not archivos:   # se cortó antes de guardar nada: no hay video que perder
        _borrar_en_aws(nombre)
        return False
    total = sum(a["bytes"] for a in archivos)
    from app.directos import limpieza
    if not limpieza.hacer_sitio(total * 5):   # pedazos + tomas + FLV + MP4, con holgura
        raise NubeError("no hay espacio en el disco para unir el directo")
    for a in archivos:
        if _detener.is_set():
            return False
        _bajar(a, temporal / "pedazos" / a["nombre"])

    armado = temporal / "armado"
    shutil.rmtree(armado, ignore_errors=True)
    armado.mkdir(parents=True)
    trozo_min = _trozo_min(cap["nicho"], cap["plataforma"], cap["usuario"])
    inicio = _hora_local(cap.get("inicio"))
    _estado["uniendo"] = True
    lista = _armar(_juntar_tomas(temporal, archivos), armado, trozo_min, inicio)
    directos.escribir_json(armado / directos.ARCHIVO_ESTADO, {
        "nicho": cap["nicho"], "plataforma": cap["plataforma"], "usuario": cap["usuario"],
        "url": f"https://www.tiktok.com/@{cap['usuario']}/live", "pid": None, "origen": "nube",
        "estado": "terminado" if cap.get("estado") == "terminado" else "error", "motivo": cap.get("motivo") or "",
        "inicio": inicio.isoformat(timespec="seconds"),
        "fin": _hora_local(cap["fin"]).isoformat(timespec="seconds") if cap.get("fin") else lista[-1]["fin"],
        "trozo_min": trozo_min, "trozos": lista})
    os.replace(armado, final)   # aparece completa o no aparece
    _borrar_en_aws(nombre)
    shutil.rmtree(temporal, ignore_errors=True)
    print(f"[NUBE] {nombre}: {len(lista)} trozo(s) descargados", flush=True)
    return True


def _borrar_en_aws(nombre: str) -> None:
    r = _llamar("directo_borrar", captura=nombre)
    if not r.get("ok"):
        raise NubeError(r.get("mensaje") or "AWS no borró la copia")


def traer_pendientes() -> int:
    """Baja todo lo que ya terminó. Un directo con problemas no frena a los demás."""
    if not _candado_descarga.acquire(blocking=False):
        return 0
    nuevos = 0
    try:
        # Del más antiguo al más nuevo (CLIP-178): AWS los lista por nombre de cuenta, y el cupo de la noche se llena según llegan
        for cap in sorted(_estado["capturas"], key=lambda c: c.get("inicio") or ""):
            if cap.get("estado") == "grabando" or _detener.is_set():
                continue
            nombre = cap["captura"]
            _estado.update(descargando=nombre, uniendo=False)
            try:
                nuevos += traer(cap)
                _estado["errores"].pop(nombre, None)
                _estado["capturas"] = [c for c in _estado["capturas"] if c["captura"] != nombre]
            except Exception as e:  # noqa: BLE001
                if not isinstance(e, NubeError):
                    traceback.print_exc()
                _estado["errores"][nombre] = str(e) if isinstance(e, NubeError) else type(e).__name__
        return nuevos
    finally:
        _estado.update(descargando=None, uniendo=False)
        _candado_descarga.release()


# ── Procesar a pedido ────────────────────────────────────────

def pedir_proceso(carpeta: str, trozos: list[str] | None = None) -> None:
    """Todos los trozos, o solo los elegidos (CLIP-162). Pedir más trozos después se suma a lo ya pedido."""
    ruta = STREAM_DATA / Path(carpeta).name
    cap = directos.leer_json(ruta / directos.ARCHIVO_ESTADO)
    if not cap or not carpeta.startswith(directos.PREFIJO):
        raise ValueError("No existe esa captura")
    if trozos is not None:
        if not trozos or set(trozos) - {t["id"] for t in cap.get("trozos") or []}:
            raise ValueError("Elige trozos de ese directo")
        antes = trozos_pedidos(carpeta)
        trozos = None if antes is None else sorted(antes | set(trozos))
    directos.escribir_json(ruta / FLAG_PROCESAR, {"ts": datetime.now().isoformat(timespec="seconds"), "trozos": trozos})


def trozos_pedidos(carpeta: str) -> set[str] | None:
    """Los trozos que el operador mandó a procesar; None = todos. Antes de CLIP-162 el archivo solo tenía la hora."""
    try:
        pedido = json.loads((STREAM_DATA / carpeta / FLAG_PROCESAR).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    except ValueError:
        return None
    trozos = pedido.get("trozos") if isinstance(pedido, dict) else None
    return None if trozos is None else set(trozos)


# ── Hilos ────────────────────────────────────────────────────

def _bucle_latido() -> None:
    while not _detener.is_set():
        if disponible():
            try:
                latido()
            except Exception as e:  # noqa: BLE001 — sin red: se reintenta en la vuelta siguiente
                print(f"[NUBE] latido: {type(e).__name__}", flush=True)
        _despertar.wait(LATIDO_S)
        _despertar.clear()


def _limpiar() -> None:
    """CLIP-179. Si falla, los directos se traen igual."""
    from app.directos import limpieza
    try:
        limpieza.limpiar()
    except Exception as e:  # noqa: BLE001
        print(f"[LIMPIEZA] {type(e).__name__}: {e}", flush=True)


def _bucle_descarga() -> None:
    while not _detener.is_set():
        if disponible() or nube_maquina.activa():
            try:
                if nube_maquina.activa():
                    _limpiar()
                    nube_maquina.enviar_cuentas()
                consultar()
                traer_pendientes()
                if nube_maquina.activa():   # sin la vigilancia, nadie más lanza los trozos que quedaron en espera
                    from app.directos import vigilante
                    vigilante.procesar_en_segundo_plano()
            except Exception as e:  # noqa: BLE001
                _estado["error"] = str(e) or type(e).__name__
        _detener.wait(CONSULTA_S)


def iniciar() -> None:
    if any(h.is_alive() for h in _hilos):
        return
    _detener.clear()
    _hilos[:] = [threading.Thread(target=_bucle_descarga, name="nube-descarga", daemon=True)]
    if not nube_maquina.activa():
        _hilos.append(threading.Thread(target=_bucle_latido, name="nube-latido", daemon=True))
    for h in _hilos:
        h.start()


def detener() -> None:
    _detener.set()
    _despertar.set()
