"""
env_manager.py — Ver/editar las variables de .env que hoy se editan a mano
(COLAB_TRANSCRIBE_URL en particular: cambia cada vez que se reinicia el
notebook de Colab, porque el túnel de Cloudflare es efímero).

Solo gestiona el set fijo de claves en ENV_FIELDS — no es un editor de .env
genérico. Los secretos (ANTHROPIC_API_KEY, HF_TOKEN, COLAB_AUTH_TOKEN) nunca
se devuelven en texto plano por la API, solo enmascarados; se pueden
sobreescribir pero no leer de vuelta.

Escribir acá no afecta al proceso del backend en sí (no usa estas variables
directamente) — pipeline.py hace su propio load_dotenv() al arrancar como
subproceso nuevo, así que un cambio guardado acá aplica desde la
PRÓXIMA corrida lanzada, no reinicia nada. Excepción: COLAB_TRANSCRIBE_URL y
COLAB_AUTH_TOKEN se releen del archivo en cada intento de transcripción
(video_transcriber._colab_config), así que también los toma el siguiente
reintento de una corrida en curso.
"""

from pathlib import Path

from dotenv import dotenv_values, set_key

from app.paths import PROJECT_ROOT

def _resolver_env() -> Path:
    """legacy/.env si existe; si no, el .env de la raíz del repo (en la laptop del operador vive ahí: sin esto las
    credenciales de TikTok/YouTube no se encontraban y la publicación quedaba en 'requiere_reconexion')."""
    propio, raiz = PROJECT_ROOT / ".env", PROJECT_ROOT.parent / ".env"
    return propio if propio.exists() or not raiz.exists() else raiz


ENV_PATH = _resolver_env()

_SI_NO = [{"valor": "si", "etiqueta": "Activada"}, {"valor": "no", "etiqueta": "Apagada"}]

ENV_FIELDS = [
    {
        "key": "EDICION_TITULO_MARCA",
        "seccion": "edicion",
        "avanzado": False,
        "label": "Título de marca",
        "secret": False,
        "opciones": _SI_NO,
        "help": "Tipografía grande con el color de la cuenta y emojis. Apagada: el título de siempre. "
                "En cada clip puedes quitarlo o dejarlo solo al inicio desde Revisión → Editar.",
    },
    {
        "key": "EDICION_MARCA_AGUA",
        "seccion": "edicion",
        "avanzado": False,
        "label": "Marca de agua",
        "secret": False,
        "opciones": _SI_NO,
        "help": "El logo de la cuenta, chico, en la esquina inferior derecha, durante todo el clip.",
    },
    {
        "key": "EDICION_PANTALLA_PARTIDA",
        "seccion": "edicion",
        "avanzado": False,
        "label": "Pantalla partida",
        "secret": False,
        "opciones": _SI_NO,
        "help": "Solo con video horizontal: en planos de dos personas, una arriba y otra abajo; en montajes con "
                "recuadros (si el canal tiene plantilla), el material de archivo abajo. En primeros planos, el "
                "encuadre de siempre.",
    },
    {
        "key": "EDICION_IMAGEN_ABAJO",
        "seccion": "edicion",
        "avanzado": False,
        "label": "Foto abajo",
        "secret": False,
        "opciones": _SI_NO,
        "help": "Solo con video horizontal: el video arriba y, abajo, una foto del producto que eliges en Revisión → "
                "Editar, todo el clip o solo unos segundos. Sin foto elegida, el clip sale como siempre.",
    },
    {
        "key": "EDICION_LOGO_AJENO",
        "seccion": "edicion",
        "avanzado": False,
        "label": "Difuminar logos ajenos",
        "secret": False,
        "opciones": _SI_NO,
        "help": "Si la grabación trae el logo de otra app (PRISM Live o Kick), lo difumina en cada clip: TikTok no "
                "recomienda videos con el logo de otro. Si no lo encuentra no toca nada, y si duda avisa en Revisión.",
    },
    {
        "key": "EDICION_PLACA_FINAL",
        "seccion": "edicion",
        "avanzado": False,
        "label": "Placa final",
        "secret": False,
        "opciones": [
            {"valor": "no", "etiqueta": "Apagada"},
            {"valor": "mitad", "etiqueta": "En la mitad de los clips (para medir si ayuda)"},
            {"valor": "todos", "etiqueta": "En todos los clips"},
        ],
        "help": "2,5 s al final con el sello de la cuenta. No se pone si el clip pasaría de 90 s (límite de Facebook).",
    },
    {
        "key": "TRANSCRIPCION_MOTOR",
        "seccion": "transcripcion",
        "avanzado": False,
        "label": "Motor de transcripción",
        "secret": False,
        "opciones": [
            {"valor": "groq", "etiqueta": "Groq (recomendado): dos modelos combinados, sin levantar nada"},
            {"valor": "colab", "etiqueta": "Colab: GPU del notebook, hay que levantarlo; marca hablantes"},
        ],
        "help": "Se relee en cada trozo: el cambio aplica al siguiente sin reiniciar. "
                "Si el elegido falla entra el otro, si está disponible. Esta PC nunca transcribe. "
                "Los directos no dependen de Colab.",
    },
    {
        "key": "GROQ_API_KEY",
        "seccion": "transcripcion",
        "avanzado": False,
        "label": "Llave de Groq",
        "secret": True,
        "help": "Se crea gratis en console.groq.com (API Keys). También sirve de respaldo si Colab está apagado.",
    },
    {
        "key": "COLAB_TRANSCRIBE_URL",
        "seccion": "transcripcion",
        "avanzado": False,
        "label": "URL de transcripción (Colab)",
        "secret": False,
        "help": "URL del túnel de Colab (con o sin /transcribe) — cambia cada vez que reinicias el notebook. "
                "Un cambio aplica también al siguiente reintento de una corrida en curso.",
    },
    {
        "key": "COLAB_AUTH_TOKEN",
        "seccion": "transcripcion",
        "avanzado": False,
        "label": "Token de auth de Colab",
        "secret": True,
        "help": "Debe coincidir con AUTH_TOKEN del notebook.",
    },
    {
        "key": "AI_PROVIDER",
        "seccion": "ia",
        "avanzado": False,
        "label": "Proveedor de IA",
        "secret": False,
        "help": "claude_cli (default: Claude Code con la sesión de esta máquina, sin API key), "
                "anthropic (API real) o manual (solo depuración).",
    },
    {
        "key": "ANTHROPIC_API_KEY",
        "seccion": "ia",
        "avanzado": True,
        "label": "Anthropic API key",
        "secret": True,
        "help": "Solo si AI_PROVIDER=anthropic.",
    },
    {
        "key": "HF_TOKEN",
        "seccion": "transcripcion",
        "avanzado": True,
        "label": "Hugging Face token",
        "secret": True,
        "help": "Opcional — activa diarización de hablantes (pyannote) en WhisperX.",
    },
    {
        "key": "TIKTOK_CLIENT_KEY",
        "seccion": "tiktok",
        "avanzado": False,
        "label": "TikTok — Client key",
        "secret": False,
        "help": "De tu app en TikTok for Developers (producto Content Posting API, permiso video.upload). "
                "Se usa al conectar una cuenta real en Publicaciones.",
    },
    {
        "key": "TIKTOK_CLIENT_SECRET",
        "seccion": "tiktok",
        "avanzado": False,
        "label": "TikTok — Client secret",
        "secret": True,
        "help": "De la misma app de TikTok for Developers.",
    },
    {
        "key": "TIKTOK_REDIRECT_URI",
        "seccion": "tiktok",
        "avanzado": True,
        "label": "TikTok — Redirect URI",
        "secret": False,
        "help": "Exactamente la registrada en la app de TikTok (tiene que ser https). No hace falta que cargue: "
                "al conectar, pegas en el panel la URL a la que te devolvió TikTok.",
    },
    {
        "key": "YOUTUBE_CLIENT_ID",
        "seccion": "youtube",
        "avanzado": False,
        "label": "YouTube — Client ID",
        "secret": False,
        "help": "Del cliente OAuth (tipo Aplicación web) de tu proyecto en Google Cloud con YouTube Data API v3 "
                "activada. Se usa al conectar el canal en Publicaciones → YouTube Shorts.",
    },
    {
        "key": "YOUTUBE_CLIENT_SECRET",
        "seccion": "youtube",
        "avanzado": False,
        "label": "YouTube — Client secret",
        "secret": True,
        "help": "Del mismo cliente OAuth de Google Cloud.",
    },
    {
        "key": "YOUTUBE_REDIRECT_URI",
        "seccion": "youtube",
        "avanzado": True,
        "label": "YouTube — Redirect URI",
        "secret": False,
        "help": "Opcional. Por defecto http://localhost:8000/publicaciones/cuentas/youtube/callback; tiene que "
                "estar registrada tal cual en el cliente OAuth de Google.",
    },
    {
        "key": "FACEBOOK_APP_ID",
        "seccion": "facebook",
        "avanzado": False,
        "label": "Facebook — App ID",
        "secret": False,
        "help": "De tu app en developers.facebook.com (caso de uso: administrar Páginas / publicar). Se usa al "
                "conectar la Página del cliente en Publicaciones → Facebook Reels.",
    },
    {
        "key": "FACEBOOK_APP_SECRET",
        "seccion": "facebook",
        "avanzado": False,
        "label": "Facebook — App secret",
        "secret": True,
        "help": "De la misma app (Configuración de la app → Básica → Clave secreta).",
    },
    {
        "key": "FACEBOOK_CONFIG_ID",
        "seccion": "facebook",
        "avanzado": False,
        "label": "Facebook — ID de configuración (Login para empresas)",
        "secret": False,
        "help": "Inicio de sesión con Facebook para empresas → Configuraciones: la configuración con token de "
                "usuario y los permisos pages_show_list, pages_manage_posts y pages_read_engagement. Vacío = "
                "Facebook Login clásico.",
    },
    {
        "key": "FACEBOOK_REDIRECT_URI",
        "seccion": "facebook",
        "avanzado": True,
        "label": "Facebook — Redirect URI",
        "secret": False,
        "help": "Opcional. Por defecto http://localhost:8000/publicaciones/cuentas/facebook/callback (en modo "
                "desarrollo Meta acepta localhost); si cambia, regístrala en Facebook Login → Configuración.",
    },
    {
        "key": "PUBLICACION_REMOTO",
        "seccion": "pruebas",
        "avanzado": True,
        "label": "Publicación — servicio remoto (publicación delegada)",
        "secret": False,
        "help": "CLIP-108. Vacío = ninguna cuenta puede publicar en modo remoto. 'simulado' = servicio remoto "
                "de prueba dentro de esta PC (solo cuentas simuladas, no publica de verdad). 'aws' = servicio "
                "en AWS (CLIP-109/110: Facebook, TikTok y YouTube; ver infra/aws/README.md). Aplica desde la "
                "siguiente revisión.",
    },
    {
        "key": "PUBLICACION_AWS_PERFIL",
        "seccion": "pruebas",
        "avanzado": True,
        "label": "Publicación — perfil de AWS de la PC",
        "secret": False,
        "help": "CLIP-109. Perfil local de AWS CLI con el que la PC habla con el servicio remoto (vacío = "
                "'clipeo-pc'). Solo el nombre: la llave la guarda AWS CLI en esta PC, nunca en Clipeo.",
    },
    {
        "key": "PUBLICACION_PRESUPUESTO_ENCARGOS_S",
        "seccion": "pruebas",
        "avanzado": True,
        "label": "Publicación — segundos por revisión para subir clips al remoto",
        "secret": False,
        "help": "CLIP-113. Vacío = 120 (sube unos pocos por revisión y no frena a las cuentas locales). "
                "0 = sin límite: una revisión sube toda la cola de las cuentas remotas (puede tardar una "
                "hora o más según la subida). Aplica desde la siguiente revisión, sin reiniciar.",
    },
    {
        "key": "PUBLICACION_SIMULAR_FALLA",
        "seccion": "pruebas",
        "avanzado": True,
        "label": "Publicación — simular falla (solo cuentas de prueba)",
        "secret": False,
        "help": "Vacío = el envío simulado sale bien. Para probar el panel: red, token, pendientes, formato "
                "o sin_confirmar. Aplica desde el siguiente envío, no afecta cuentas reales.",
    },
]

_VALID_KEYS = {f["key"] for f in ENV_FIELDS}


def _mask(value: str) -> str:
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:4]}···{value[-4:]}"


def list_env_status() -> list[dict]:
    values = dotenv_values(str(ENV_PATH)) if ENV_PATH.exists() else {}
    resultado = []
    for field in ENV_FIELDS:
        raw = (values.get(field["key"]) or "").strip()
        resultado.append({
            "key": field["key"],
            "label": field["label"],
            "help": field["help"],
            "secret": field["secret"],
            "seccion": field["seccion"],
            "avanzado": field["avanzado"],
            "is_set": bool(raw),
            "value": "" if field["secret"] else raw,
            "masked_value": _mask(raw) if field["secret"] and raw else "",
            "opciones": field.get("opciones", []),
        })
    return resultado


def update_env(updates: dict[str, str]) -> None:
    claves_invalidas = set(updates) - _VALID_KEYS
    if claves_invalidas:
        raise ValueError(f"Campo(s) no editable(s): {', '.join(sorted(claves_invalidas))}")

    # Un campo con opciones cerradas solo acepta una de ellas (o vacío = el valor por defecto).
    for field in ENV_FIELDS:
        valor = (updates.get(field["key"]) or "").strip()
        permitidos = [o["valor"] for o in field.get("opciones", [])]
        if valor and permitidos and valor not in permitidos:
            raise ValueError(f"{field['label']}: «{valor}» no es válido (usa {' o '.join(permitidos)})")

    if not ENV_PATH.exists():
        ENV_PATH.touch()

    for key, value in updates.items():
        set_key(str(ENV_PATH), key, value.strip(), quote_mode="never")


def edicion_del_cliente(nicho: str) -> list[dict]:
    """CLIP-149: cada herramienta de edición con el valor general y el propio del cliente ("" = igual que general)."""
    from edicion_video.marca import clave_cliente
    valores = dotenv_values(str(ENV_PATH)) if ENV_PATH.exists() else {}
    return [{"key": f["key"], "label": f["label"], "help": f["help"], "opciones": f["opciones"],
             "general": (valores.get(f["key"]) or "").strip() or f["opciones"][0]["valor"],
             "propio": (valores.get(clave_cliente(f["key"], nicho)) or "").strip()}
            for f in ENV_FIELDS if f["seccion"] == "edicion"]


def fijar_edicion_del_cliente(nicho: str, key: str, valor: str) -> None:
    from edicion_video.marca import clave_cliente
    campo = next((f for f in ENV_FIELDS if f["key"] == key and f["seccion"] == "edicion"), None)
    if not campo:
        raise ValueError(f"«{key}» no es una herramienta de edición")
    if valor and valor not in [o["valor"] for o in campo["opciones"]]:
        raise ValueError(f"{campo['label']}: «{valor}» no es válido")
    escribir_clave_interna(clave_cliente(key, nicho), valor)


def escribir_clave_interna(key: str, value: str) -> None:
    """Escribe una clave que la app gestiona por su cuenta y no se edita como campo (p. ej. AI_CLI_PERFIL, CLIP-83)."""
    if not ENV_PATH.exists():
        ENV_PATH.touch()
    set_key(str(ENV_PATH), key, value.strip(), quote_mode="never")
