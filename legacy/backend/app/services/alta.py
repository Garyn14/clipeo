"""
alta.py — CLIP-152: crear un cliente desde el panel.

Escribe los cuatro archivos que antes se hacían a mano (docs/ONBOARDING.md): el perfil del nicho a partir de una
plantilla, la entidad, las cuentas y las fuentes. Nunca pisa un archivo existente y, si algo falla, borra solo lo que
creó en esa llamada. No agrega canales, directos ni cuentas de publicación: nada arranca solo.
"""

import re
import unicodedata

import yaml

from app.paths import CONFIG_DIR, CONTEXTO_DIR, PROJECT_ROOT
from app.services import clientes
from core import exclusion

INVESTIGACION = PROJECT_ROOT / "investigacion"
PLANTILLA = PROJECT_ROOT / "contexto" / "plantillas" / "nicho.yaml"
# Nombres que Windows no acepta como archivo, más los que el panel o el pipeline ya usan para otra cosa
RESERVADOS = {"con", "prn", "aux", "nul", *(f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)),
              "default", "descarte", "directo"}


class AltaError(ValueError):
    pass


class _Dumper(yaml.SafeDumper):
    """Los textos de varias líneas (prompts) salen como bloque `|`, para poder leerlos y editarlos."""


_Dumper.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))


def id_de(nombre: str) -> str:
    """«Tío Yolu» → tio_yolu."""
    plano = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", plano).strip("_")[:40].rstrip("_")


def _ocupados() -> set[str]:
    ids = {c["nicho"] for c in clientes.listar()}
    for carpeta in (CONTEXTO_DIR / "nichos", CONTEXTO_DIR / "entidades", CONFIG_DIR):
        ids |= {f.stem for f in carpeta.glob("*.yaml")}
    return ids | {p.name for p in INVESTIGACION.glob("*") if p.is_dir()}


def _validar_id(nicho: str) -> None:
    if len(nicho) < 3 or nicho in RESERVADOS:
        raise AltaError("Escribe un nombre de al menos 3 letras.")
    for otro in _ocupados():
        # Los eventos de aprendizaje se buscan por «<id>_*»: «franco» leería también los de «franco_vidal»
        if nicho == otro:
            raise AltaError(f"Ya existe «{otro}». Usa otro nombre.")
        if nicho.startswith(f"{otro}_") or otro.startswith(f"{nicho}_"):
            raise AltaError(f"El nombre se confunde con «{otro}», que ya existe. Usa uno más distinto.")


def _rellenar(nodo, valores: dict[str, str]):
    if isinstance(nodo, dict):
        return {k: _rellenar(v, valores) for k, v in nodo.items()}
    if isinstance(nodo, list):
        return [_rellenar(v, valores) for v in nodo]
    if isinstance(nodo, str):
        return re.sub(r"\[\[(\w+)\]\]", lambda m: valores[m.group(1)], nodo)
    return nodo


def _lineas(texto: str) -> list[str]:
    return [" ".join(l.split()) for l in (texto or "").splitlines() if l.strip()]


def _archivos(nicho: str, nombre: str, descripcion: list[str], venta: str, palabras: list[str], reglas: list[str],
              tiktok: str) -> list[tuple]:
    valores = {"ID": nicho, "NOMBRE": nombre, "DESCRIPCION": "\n".join(descripcion),
               "HASHTAG": "#" + nicho.replace("_", ""), "REGLAS": "\n".join(f"- {r}" for r in reglas)}
    perfil = _rellenar(yaml.safe_load(PLANTILLA.read_text(encoding="utf-8")), valores)
    perfil["publicacion"]["tiktok_perfil"] = f"@{tiktok}" if tiktok else ""
    if venta:
        perfil["objetivo"]["venta"] = venta
    entidad = {"entidad": {"id": nicho, "nombre": nombre, "apodos": []},
               "lore": {"descripcion": "\n".join(descripcion), "vocabulario": []}}
    cuentas = {"cuentas": [{"cuenta": tiktok, "tipo": "propia", "universo": nicho}] if tiktok else []}
    fuentes = {"activo": True, "cliente": nombre, "sobre": nicho, "ventana_inicial_dias": 7,
               "palabras_clave": palabras, "canales": []}
    # fuentes.yaml va al final: es el que hace aparecer al cliente en la portada
    return [(CONTEXTO_DIR / "nichos" / f"{nicho}.yaml", "Perfil básico creado desde el panel. Ver docs/ONBOARDING.md.", perfil),
            (CONTEXTO_DIR / "entidades" / f"{nicho}.yaml", "Personaje: completar apodos e historia.", entidad),
            (INVESTIGACION / nicho / "cuentas.yaml", "Cuentas de TikTok que mide investigacion/recolectar.py.", cuentas),
            (INVESTIGACION / nicho / "fuentes.yaml", "Los canales se agregan en el panel → Fuentes.", fuentes)]


def crear(nombre: str, descripcion: str, venta: str = "", palabras_clave: list[str] | None = None, reglas: str = "",
          tiktok: str = "") -> dict:
    nombre = " ".join((nombre or "").split())
    if len(nombre) > 60:
        raise AltaError("El nombre es muy largo (60 letras como máximo).")
    nicho = id_de(nombre)
    _validar_id(nicho)
    lineas = _lineas(descripcion)
    if not lineas:
        raise AltaError("Cuenta en una o dos frases quién es y qué hace: la IA lo usa para elegir los momentos.")
    tiktok = (tiktok or "").strip().lstrip("@")
    if tiktok and not re.fullmatch(r"[\w.]{2,24}", tiktok, re.ASCII):
        raise AltaError("La cuenta de TikTok debe ser solo el usuario, por ejemplo @nandoclips08.")
    motivo = exclusion.motivo(persona=nombre) or exclusion.motivo(canal=nombre)
    if motivo:
        raise AltaError(f"No se puede crear: {motivo}.")
    palabras = list(dict.fromkeys(" ".join(p.split()).lower() for p in [nombre, *(palabras_clave or [])] if p.strip()))

    creados = []
    try:
        for ruta, nota, datos in _archivos(nicho, nombre, lineas, " ".join((venta or "").split()), palabras,
                                           _lineas(reglas), tiktok):
            if not ruta.parent.exists():
                ruta.parent.mkdir(parents=True)
                creados.append(ruta.parent)
            texto = f"# {nota}\n" + yaml.dump(datos, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=110)
            with ruta.open("x", encoding="utf-8") as f:      # "x": falla si el archivo ya existe
                creados.append(ruta)
                f.write(texto)
    except Exception as e:
        for ruta in reversed(creados):
            ruta.rmdir() if ruta.is_dir() else ruta.unlink(missing_ok=True)
        if isinstance(e, FileExistsError):
            raise AltaError(f"Ya existe un archivo de «{nicho}». Usa otro nombre.") from e
        raise
    return next(c for c in clientes.listar() if c["nicho"] == nicho)


def pendientes(nicho: str) -> dict:
    """Qué falta para completar el alta (las cuentas de publicación las sabe Publicaciones)."""
    fuentes = clientes._yaml(INVESTIGACION / nicho / "fuentes.yaml")
    perfil = clientes._yaml(CONTEXTO_DIR / "nichos" / f"{nicho}.yaml")
    return {"canales": len(fuentes.get("canales") or []),
            "perfil_basico": bool((perfil.get("nicho") or {}).get("perfil_basico")),
            "memoria": (INVESTIGACION / nicho / "referencias.yaml").exists()}
