"""
evaluar.py — Evalúa el juez del piloto contra los casos de referencia de un nicho.

Por cada caso ejecuta `legacy/agentes/juez.py::run_juez` sobre el candidato, con la memoria del
nicho, y compara `publicar` (y `tipo`, si el caso lo trae) con lo esperado.

Sin filtración: en un caso que sale de una corrección del editor, esa misma corrección se quita
del prompt del juez mientras se evalúa (si no, el juez "vería la respuesta").

Uso (desde la raíz del repo):
    python -m evaluacion.evaluar zapatillas_peru                 # casos reales
    python -m evaluacion.evaluar zapatillas_peru --sinteticos    # + casos sintéticos de prueba
    python -m evaluacion.evaluar zapatillas_peru --proveedor manual

IA: AI_PROVIDER (por defecto claude_cli: Claude Code de la máquina, sin API de pago).
Escribe evaluacion/resultados/<fecha>_<nicho>.json e imprime un resumen.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import yaml

from evaluacion import _legacy  # noqa: F401  (agrega legacy/ al sys.path)
from evaluacion import casos as casos_mod

DIR_RESULTADOS = Path(__file__).resolve().parent / "resultados"


def _a_segundos(ts: str) -> int:
    partes = [int(p) for p in str(ts).strip().split(":")]
    s = 0
    for p in partes:
        s = s * 60 + p
    return s


def _quitar_pistas(memoria: Path, nicho: str, clave: str | None) -> None:
    """CLIP-159: la memoria cita con sus vistas algunos clips propios que también son casos. Al evaluar uno, se borra lo
    que habla de él (`casos/<nicho>.pistas.yaml`: {clave: [textos]}); si no, el juez vería la respuesta."""
    archivo = casos_mod.DIR_CASOS / f"{nicho}.pistas.yaml"
    if not (clave and archivo.exists() and memoria.exists()):
        return
    texto = memoria.read_text(encoding="utf-8")
    for pista in (yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}).get(clave, []):
        texto = re.sub(r"\s+".join(re.escape(p) for p in pista.split()), "", texto)
    memoria.write_text(texto, encoding="utf-8")


def _preparar_memoria(raiz_tmp: Path, nicho: str, excluir: str | None) -> None:
    """Copia la memoria del nicho a raiz_tmp/investigacion/<nicho>/, sin la corrección `excluir`."""
    from investigacion import comun

    origen = comun.carpeta_nicho(nicho)
    destino = raiz_tmp / "investigacion" / nicho
    destino.mkdir(parents=True, exist_ok=True)
    if (origen / "referencias.yaml").exists():
        shutil.copy(origen / "referencias.yaml", destino / "referencias.yaml")
    _quitar_pistas(destino / "referencias.yaml", nicho, excluir)
    ejemplos = origen / "ejemplos_propios.yaml"
    if ejemplos.exists():   # CLIP-159: el propio caso no puede estar entre los ejemplos que ve el juez
        datos = yaml.safe_load(ejemplos.read_text(encoding="utf-8")) or {}
        datos = {k: [e for e in v or [] if e.get("clip") != excluir] for k, v in datos.items()}
        (destino / "ejemplos_propios.yaml").write_text(yaml.safe_dump(datos, allow_unicode=True), encoding="utf-8")
    correcciones = origen / "correcciones.jsonl"
    if correcciones.exists():
        lineas = []
        for linea in correcciones.read_text(encoding="utf-8").splitlines():
            if not linea.strip():
                continue
            r = json.loads(linea)
            if excluir and f"{r.get('session_id')}/{r.get('clip_id')}" == excluir:
                continue
            lineas.append(linea)
        (destino / "correcciones.jsonl").write_text("\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8")


@functools.lru_cache(maxsize=None)
def _config_juez(nicho: str) -> dict:
    """Bloque `juez` del nicho (umbral de fuerza, CLIP-32), igual que en el pipeline."""
    from evaluacion.cobertura import cargar_config

    try:
        return dict(cargar_config(nicho).get("juez") or {})
    except Exception:   # nicho sin config v2 (p. ej. en tests): sin umbral
        return {}


def evaluar_caso(caso: dict, direccion: bool = False) -> dict:
    """Ejecuta el juez sobre un caso (con dirección editorial si se pide) y devuelve el resultado."""
    from agentes import juez
    from investigacion import comun

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        _preparar_memoria(tmp, caso["nicho"], caso.get("clave_correccion"))
        session_dir = tmp / "sesion"
        chunk_dir = session_dir / "chunks" / "chunk_001"
        chunk_dir.mkdir(parents=True)
        video = caso.get("video") or {}
        (session_dir / "metadata.json").write_text(
            json.dumps({"title": video.get("titulo"), "uploader": video.get("canal")}, ensure_ascii=False),
            encoding="utf-8",
        )
        cand = caso["candidato"]
        rangos = [{
            "conservar": True,
            "inicio": cand["inicio"],
            "fin": cand["fin"],
            "duracion_segundos": _a_segundos(cand["fin"]) - _a_segundos(cand["inicio"]),
            # Igual que en producción (CLIP-29): pistas del detector y hablantes identificados.
            **({"pico_original": caso["pico"]} if caso.get("pico") else {}),
        }]
        if caso.get("hablantes"):
            (chunk_dir / "speaker_map.json").write_text(json.dumps(caso["hablantes"], ensure_ascii=False), encoding="utf-8")

        raiz_original = comun.RAIZ
        comun.RAIZ = tmp
        try:
            if direccion:   # CLIP-31: el juez evalúa el clip dirigido
                from agentes.direccion import run_direccion
                from evaluacion.cobertura import cargar_config
                rangos = run_direccion(rangos, transcripcion=caso["transcripcion"], config=cargar_config(caso["nicho"]))
            salida = juez.run_juez(
                rangos,
                transcripcion=caso["transcripcion"],
                config={"meta": {"id": caso["nicho"]}, "juez": _config_juez(caso["nicho"])},
                session_dir=session_dir,
                chunk_dir=chunk_dir,
            )
            if salida.get("omitido"):
                return {"id": caso["id"], "error": f"juez omitido: {salida.get('nota')}"}
            decision = json.loads((chunk_dir / "juez.json").read_text(encoding="utf-8"))["decisiones"][0]
        except Exception as e:  # noqa: BLE001 — un caso fallido no detiene la evaluación
            return {"id": caso["id"], "error": f"{type(e).__name__}: {e}"}
        finally:
            comun.RAIZ = raiz_original

    esperado = caso["esperado"]
    resultado = {
        "id": caso["id"],
        "origen": caso["origen"],
        "esperado_publicar": esperado["publicar"],
        "obtenido_publicar": bool(decision.get("publicar")),
        "acierto": bool(decision.get("publicar")) == esperado["publicar"],
        "tipo_esperado": esperado.get("tipo"),
        "tipo_obtenido": decision.get("tipo"),
        "fuerza": decision.get("fuerza"),
        "titulo": " / ".join(x for x in (decision.get("linea1"), decision.get("linea2")) if x),
        "por_que": decision.get("por_que"),
        "plan_edicion": (decision.get("rango") or {}).get("plan_edicion"),
    }
    if esperado.get("tipo"):
        resultado["acierto_tipo"] = decision.get("tipo") == esperado["tipo"]
    return resultado


def _preparar_proceso(raiz: str | None) -> None:
    if raiz:
        from investigacion import comun
        comun.RAIZ = Path(raiz)


def evaluar_todos(casos: list[dict], direccion: bool = False, paralelo: int = 1, raiz: str | None = None) -> list[dict]:
    """Los casos en orden. En paralelo van en procesos aparte: evaluar_caso cambia comun.RAIZ, que es global."""
    if paralelo <= 1:
        return [evaluar_caso(c, direccion=direccion) for c in casos]
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(paralelo, initializer=_preparar_proceso, initargs=(raiz,)) as ex:
        return list(ex.map(functools.partial(evaluar_caso, direccion=direccion), casos))


def resumir(resultados: list[dict]) -> dict:
    validos = [r for r in resultados if "error" not in r]
    tp = sum(1 for r in validos if r["esperado_publicar"] and r["obtenido_publicar"])
    fp = sum(1 for r in validos if not r["esperado_publicar"] and r["obtenido_publicar"])
    tn = sum(1 for r in validos if not r["esperado_publicar"] and not r["obtenido_publicar"])
    fn = sum(1 for r in validos if r["esperado_publicar"] and not r["obtenido_publicar"])
    con_tipo = [r for r in validos if "acierto_tipo" in r]

    def _div(a: int, b: int) -> float | None:
        return round(a / b, 3) if b else None

    return {
        "casos": len(resultados),
        "evaluados": len(validos),
        "errores": len(resultados) - len(validos),
        "acierto": _div(tp + tn, len(validos)),
        "precision": _div(tp, tp + fp),   # de lo que el juez publica, cuánto debía publicarse
        "recall": _div(tp, tp + fn),      # de lo que debía publicarse, cuánto publica el juez
        "matriz": {"vp": tp, "fp": fp, "vn": tn, "fn": fn},
        "acierto_tipo": _div(sum(1 for r in con_tipo if r["acierto_tipo"]), len(con_tipo)),
    }


def variacion(corridas: list[dict], metrica: str) -> dict | None:
    """Media, mínimo y máximo de una métrica del resumen entre corridas."""
    valores = [c["resumen"][metrica] for c in corridas if c["resumen"].get(metrica) is not None]
    if not valores:
        return None
    return {"media": round(sum(valores) / len(valores), 3), "min": min(valores), "max": max(valores)}


def inestables(corridas: list[dict]) -> list[str]:
    """Casos en que el juez decidió distinto (publicar / no) entre corridas."""
    por_caso: dict[str, set] = {}
    for c in corridas:
        for r in c["resultados"]:
            if "error" not in r:
                por_caso.setdefault(r["id"], set()).add(r["obtenido_publicar"])
    return sorted(cid for cid, vals in por_caso.items() if len(vals) > 1)


def _imprimir(resumen: dict, resultados: list[dict]) -> None:
    print("\n" + "═" * 60)
    for r in resultados:
        if "error" in r:
            print(f"  ⚠  {r['id']}: {r['error'][:120]}")
            continue
        marca = "✅" if r["acierto"] else "❌"
        print(f"  {marca} {r['id']:<16} esperado={'publicar' if r['esperado_publicar'] else 'no':<9} "
              f"juez={'publicar' if r['obtenido_publicar'] else 'no':<9} [{r['tipo_obtenido']}] {r['titulo'][:50]}")
    m = resumen["matriz"]
    print("─" * 60)
    print(f"  Casos: {resumen['casos']}  ·  evaluados: {resumen['evaluados']}  ·  errores: {resumen['errores']}")
    print(f"  Acierto: {resumen['acierto']}  ·  precisión: {resumen['precision']}  ·  recall: {resumen['recall']}")
    print(f"  VP={m['vp']} FP={m['fp']} VN={m['vn']} FN={m['fn']}  ·  acierto de tipo: {resumen['acierto_tipo']}")
    print("═" * 60)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("nicho")
    ap.add_argument("--sinteticos", action="store_true", help="incluir casos sintéticos de prueba")
    ap.add_argument("--solo-sinteticos", action="store_true", help="solo los casos sintéticos")
    ap.add_argument("--proveedor", help="AI_PROVIDER para esta corrida (claude_cli, manual, anthropic)")
    ap.add_argument("--repeticiones", type=int, default=1, help="corridas por caso (mide la variación de la IA)")
    ap.add_argument("--direccion", action="store_true", help="aplicar la dirección editorial antes del juez (CLIP-31)")
    ap.add_argument("--no-guardar", action="store_true", help="no escribir el archivo de resultados")
    ap.add_argument("--casos", help="solo estos ids, separados por coma")
    ap.add_argument("--paralelo", type=int, default=1, help="casos a la vez (cada uno llama a la IA)")
    ap.add_argument("--memoria", type=Path, default=None,
                    help="carpeta con investigacion/<nicho>/ que verá el juez (default: legacy/ del repo)")
    args = ap.parse_args(argv)
    raiz = str(args.memoria.resolve()) if args.memoria else None
    _preparar_proceso(raiz)

    if args.proveedor:
        os.environ["AI_PROVIDER"] = args.proveedor
    os.environ.setdefault("AI_PROVIDER", "claude_cli")

    todos = casos_mod.cargar_nicho(args.nicho, incluir_sinteticos=args.sinteticos or args.solo_sinteticos)
    if args.solo_sinteticos:
        todos = [c for c in todos if c["origen"] == "sintetico"]
    if args.casos:
        todos = [c for c in todos if c["id"] in set(args.casos.split(","))]
    if not todos:
        print(f"Sin casos para {args.nicho} en {casos_mod.DIR_CASOS}")
        return 1

    corridas = []
    for n in range(1, args.repeticiones + 1):
        print(f"[EVAL] Corrida {n}/{args.repeticiones} · {len(todos)} caso(s) de {args.nicho} · "
              f"proveedor: {os.environ['AI_PROVIDER']}")
        resultados = evaluar_todos(todos, args.direccion, args.paralelo, raiz)
        resumen = resumir(resultados)
        _imprimir(resumen, resultados)
        corridas.append({"resultados": resultados, "resumen": resumen})
    var = {m: variacion(corridas, m) for m in ("acierto", "precision", "recall")}
    inest = inestables(corridas)
    if args.repeticiones > 1:
        print(f"[EVAL] Variación entre corridas: {var}")
        print(f"[EVAL] Casos inestables (decisión distinta entre corridas): {inest or 'ninguno'}")

    if not args.no_guardar:
        DIR_RESULTADOS.mkdir(exist_ok=True)
        sufijo = "_direccion" if args.direccion else ""
        salida = DIR_RESULTADOS / f"{datetime.now():%Y%m%d_%H%M%S}_{args.nicho}{sufijo}.json"
        salida.write_text(json.dumps({
            "nicho": args.nicho,
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "proveedor": os.environ["AI_PROVIDER"],
            "repeticiones": args.repeticiones,
            "direccion": args.direccion,
            "variacion": var,
            "inestables": inest,
            "corridas": corridas,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[EVAL] Resultados: {salida.relative_to(Path.cwd()) if salida.is_relative_to(Path.cwd()) else salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
