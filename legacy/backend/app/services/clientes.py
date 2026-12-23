"""
clientes.py — CLIP-147: los clientes de la portada del panel, con su marca (CLIP-148).

La lista y el orden salen de config/clientes.yaml. Un nicho con fuentes que todavía no esté ahí también aparece, al
final, para que un cliente nuevo no quede oculto. Solo lectura.
"""

import yaml

from app.paths import CONFIG_DIR, PROJECT_ROOT

INVESTIGACION = PROJECT_ROOT / "investigacion"


def _yaml(path) -> dict:
    try:
        datos = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _marca(nicho: str, marcas: dict) -> dict | None:
    asignada = (marcas.get("nichos") or {}).get(nicho) or {}
    ficha = (marcas.get("marcas") or {}).get(asignada.get("marca"))
    if not ficha:
        return None
    return {"nombre": ficha.get("nombre", ""), "distintivo": ficha.get("distintivo", ""),
            "color": ficha.get("color", ""), "activa": bool(asignada.get("activa"))}


def listar() -> list[dict]:
    fichas = dict(_yaml(CONFIG_DIR / "clientes.yaml").get("clientes") or {})
    for f in sorted(INVESTIGACION.glob("*/fuentes.yaml")):
        fichas.setdefault(f.parent.name, {"nombre": _yaml(f).get("cliente")})
    marcas = _yaml(CONFIG_DIR / "marcas.yaml")
    return [{"nicho": nicho, "nombre": (ficha or {}).get("nombre") or nicho,
             "en_pausa": bool((ficha or {}).get("en_pausa")), "marca": _marca(nicho, marcas)}
            for nicho, ficha in fichas.items()]
