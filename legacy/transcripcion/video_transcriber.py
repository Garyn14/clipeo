"""
video_transcriber.py — Transcribe audio en la nube: Groq (dos modelos combinados) o Colab. La PC nunca transcribe
(CLIP-163): si el motor elegido falla entra el otro, y si no hay ninguno el paso espera o queda para reintentar.

Uso interno:
    from transcripcion.video_transcriber import transcribe_chunk
    path, nota = transcribe_chunk(audio_path, chunk_dir, chunk_id, offset_segundos)
"""

import sys
sys.stdout.reconfigure(encoding="utf-8")

import json
import os
import time
from pathlib import Path
from urllib.parse import urlparse
from dotenv import dotenv_values, load_dotenv
import requests

load_dotenv()

_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"          # legacy/.env
_ENV_PATH_RAIZ = Path(__file__).resolve().parents[2] / ".env"     # .env de la raíz del repo (CLIP-39)

from core.utils import setup_ffmpeg_path
setup_ffmpeg_path()


class ColabError(RuntimeError):
    """
    Fallo de la transcripción remota. `reintentable` lo lee el orquestador de pasos
    (core/pasos.py): túnel caído, timeouts o 5xx se reintentan solos; falta de URL o
    rechazo de auth (4xx) requieren corregir .env antes.
    """

    def __init__(self, mensaje: str, reintentable: bool = True):
        super().__init__(mensaje)
        self.reintentable = reintentable


def _write_word_timings(segments: list, dest_path: Path, offset_segundos: float = 0) -> int:
    """
    Persiste los timestamps por palabra que whisperx.align() ya calcula en
    result["segments"][i]["words"] pero que el .txt de salida (a nivel de
    segmento) descarta — necesarios para subtítulos animados palabra por
    palabra en edicion_video/agent4_video_cutter.py.

    Solo incluye palabras con start/end reales (whisperx a veces deja
    palabras sin alinear, ej. números o tokens raros — se omiten en vez de
    inventar un timestamp). offset_segundos ajusta a tiempo real del video
    completo, igual que ya hacen los timestamps de segmento en transcribe_chunk.

    Retorna la cantidad de palabras escritas (0 si no hay alineación disponible
    — no es un error, algunas transcripciones no logran alinear nada).
    """
    palabras = []
    for seg in segments:
        for w in seg.get("words", []):
            if "start" not in w or "end" not in w:
                continue
            palabras.append({
                "word":  w.get("word", "").strip(),
                "start": round(w["start"] + offset_segundos, 3),
                "end":   round(w["end"] + offset_segundos, 3),
            })
    dest_path.write_text(json.dumps(palabras, ensure_ascii=False), encoding="utf-8")
    return len(palabras)


def _status_reintentable(status_code: int) -> bool:
    # 401/403: token incorrecto; 404: URL vieja de otro túnel... salvo 408/429, un 4xx no
    # se arregla reintentando. Cloudflare devuelve 5xx/530 cuando el túnel está caído.
    return status_code >= 500 or status_code in (408, 429)


def _normalizar_url_colab(url: str) -> str:
    # Acepta la URL del túnel tal cual la muestra Colab, con o sin /transcribe.
    url = url.strip().rstrip("/")
    if url and not url.endswith("/transcribe"):
        url += "/transcribe"
    return url


def _colab_config() -> tuple[str, str]:
    """
    (url, token) de Colab leídos de .env en CADA llamada: el túnel cambia con cada
    reinicio del notebook, y así el siguiente reintento de una corrida en curso
    toma la URL nueva sin relanzar. El archivo gana sobre os.environ (que quedó
    con el valor del arranque); sin valor en el archivo, cae a os.environ.
    Se leen legacy/.env y el .env de la raíz del repo, en ese orden (CLIP-39: en la
    laptop del operador el .env vive en la raíz).
    """
    return _normalizar_url_colab(_valor_env("COLAB_TRANSCRIBE_URL")), _valor_env("COLAB_AUTH_TOKEN")


def _valor_env(clave: str) -> str:
    """Valor de `clave` releído de los .env (legacy/.env gana sobre el de la raíz) y, sin valor ahí, de os.environ."""
    for p in (_ENV_PATH, _ENV_PATH_RAIZ):
        if p.exists():
            valor = (dotenv_values(p).get(clave) or "").strip()
            if valor:
                return valor
    return os.environ.get(clave, "").strip()


def colab_vivo(timeout: float = 10.0) -> tuple[bool, str]:
    """CLIP-56: ¿responde el servidor de Colab? (ok, motivo). Un 401/404 también es "vivo": el túnel y el servidor
    contestan (solo falta un job o la clave). Sin respuesta, 5xx o 530 de Cloudflare = túnel caído."""
    url, token = _colab_config()
    if not url:
        return False, "sin COLAB_TRANSCRIBE_URL en .env"
    base = url[: -len("/transcribe")] if url.endswith("/transcribe") else url
    try:
        r = requests.get(f"{base}/status/_comprobar", timeout=timeout,
                         headers={"Authorization": f"Bearer {token}"} if token else {})
    except requests.RequestException:
        return False, f"el túnel de Colab no responde ({base})"
    if r.status_code in (200, 401, 404):
        return True, ""
    return False, f"el túnel de Colab responde HTTP {r.status_code} (¿notebook apagado?)"


def _transcribe_via_colab(
    audio_path: Path, timeout: int = 1800, poll_interval: int = 10, language: str = "es",
) -> dict:
    """
    Envía el audio al endpoint remoto de Colab (patrón submit+poll, para evitar
    el timeout de 100s de Cloudflare) y devuelve {"segments": [...], "language": ...}
    Lanza RuntimeError con mensaje claro si algo falla — NUNCA cae a local silenciosamente.
    """
    url, token = _colab_config()

    if not url:
        raise ColabError(
            "COLAB_TRANSCRIBE_URL no configurada en .env — no se puede usar --colab",
            reintentable=False,
        )

    size_mb = audio_path.stat().st_size / (1024 * 1024)
    print(f"[COLAB] Enviando audio ({size_mb:.1f} MB) a {url}...")

    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    t0 = time.time()
    try:
        with open(audio_path, "rb") as f:
            response = requests.post(
                url,
                files={"audio": (audio_path.name, f)},
                # Sin idioma, WhisperX lo adivina con los primeros segundos y puede
                # transcribir español como italiano (pasó en 20261002_215006)
                data={"language": language},
                headers=headers,
                timeout=120,
            )
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
        raise ColabError(
            f"Colab ({urlparse(url).netloc}) no respondió al envío en 120s — verifica que "
            f"el notebook y el túnel estén activos y que COLAB_TRANSCRIBE_URL sea la actual"
        ) from e

    if response.status_code != 202:
        raise ColabError(
            f"Colab respondió con error {response.status_code}: {response.text}",
            reintentable=_status_reintentable(response.status_code),
        )

    submit_data = response.json()
    job_id      = submit_data.get("job_id")
    if not job_id:
        raise ColabError("Colab no devolvió job_id")

    status_url = url.rsplit("/transcribe", 1)[0] + f"/status/{job_id}"
    print(f"[COLAB] Job {job_id} enviado — esperando resultado (polling cada {poll_interval}s)...")

    data = None
    while True:
        if time.time() - t0 > timeout:
            raise ColabError(
                f"Colab no terminó el job {job_id} en {timeout}s — timeout de polling"
            )

        time.sleep(poll_interval)

        try:
            status_response = requests.get(status_url, headers=headers, timeout=30)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            raise ColabError(
                f"Colab no respondió al consultar estado del job {job_id} — verifica el túnel"
            ) from e

        if status_response.status_code != 200:
            raise ColabError(
                f"Colab respondió con error {status_response.status_code} al consultar estado: {status_response.text}",
                reintentable=_status_reintentable(status_response.status_code),
            )

        status_data = status_response.json()
        status      = status_data.get("status")

        if status == "done":
            data = status_data
            detectado = (data.get("language") or "").lower()
            if detectado and detectado != language:
                # Seguir con texto en otro idioma arruina en cascada A0–A3: mejor frenar acá
                raise ColabError(
                    f"Colab transcribió en '{detectado}' en vez de '{language}' — revisa que el "
                    f"notebook use el idioma que manda el pipeline",
                    reintentable=False,
                )
            break
        elif status == "error":
            raise ColabError(status_data.get("error", "error desconocido en Colab"))
        elif status != "processing":
            raise ColabError(f"Colab devolvió un status desconocido: {status!r}")
        # status == "processing": seguir esperando

    t1 = time.time()

    t_total = t1 - t0
    t_proc  = data.get("processing_seconds")
    t_red   = t_total - t_proc if t_proc is not None else None

    print(
        f"[COLAB] Tiempo total: {t_total:.1f}s | Procesamiento GPU: "
        f"{t_proc:.1f}s | Red/subida+polling (estimado): {t_red:.1f}s"
        if t_proc is not None else
        f"[COLAB] Tiempo total: {t_total:.1f}s (notebook no reportó processing_seconds — "
        f"actualiza la celda del servidor para ver el desglose)"
    )

    return data


# ── CLIP-130: motor de transcripción remota (Colab o Groq) ─────────────────────────────────────

MOTORES = ("colab", "groq")
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODELO_DEFECTO = "whisper-large-v3"
GROQ_MODELO_APOYO = "whisper-large-v3-turbo"   # CLIP-163: segunda pasada, cubre lo que el primero se salta
GROQ_MAX_BYTES = 24 * 1024 * 1024   # límite de Groq: 25 MB por archivo (con margen)


class GroqError(RuntimeError):
    """Fallo de la transcripción con Groq. `reintentable` lo lee core/pasos.py, igual que ColabError. `espera_s`: Groq
    pidió esperar por el cupo (HTTP 429) y ese es el tiempo sugerido."""

    def __init__(self, mensaje: str, reintentable: bool = True, espera_s: float | None = None):
        super().__init__(mensaje)
        self.reintentable = reintentable
        self.espera_s = espera_s


def motor_transcripcion() -> str:
    """CLIP-130/163: motor preferido según TRANSCRIPCION_MOTOR. Sin elegir: Groq si hay llave, si no Colab. Se relee del
    .env en cada trozo, así que el cambio desde Configuración aplica al siguiente sin reiniciar nada."""
    motor = _valor_env("TRANSCRIPCION_MOTOR").lower()
    if motor in MOTORES:
        return motor
    defecto = "groq" if groq_configurado()[0] else "colab"
    if motor:
        print(f"[TRANSCRIPCION] ⚠ TRANSCRIPCION_MOTOR={motor!r} no es válido ({'/'.join(MOTORES)}): se usa {defecto}")
    return defecto


def groq_configurado() -> tuple[bool, str]:
    """(ok, motivo): ¿hay llave de Groq? Solo dice si existe, nunca su valor."""
    if _valor_env("GROQ_API_KEY"):
        return True, ""
    return False, "falta GROQ_API_KEY en .env (Configuración → Transcripción)"


def estado_transcripcion(timeout: float = 10.0, colab=None) -> dict:
    """¿Se puede transcribir ahora? Para la web y para el pipeline antes de descargar. `vivo` también es cierto cuando
    el motor elegido no está pero sí el otro (CLIP-163): `respaldo` dice cuál entraría. `colab` permite pasar un
    chequeo del túnel ya cacheado."""
    motor = motor_transcripcion()
    chequeo = {"groq": groq_configurado, "colab": colab or (lambda: colab_vivo(timeout=timeout))}
    vivo, motivo = chequeo[motor]()
    if vivo:
        return {"motor": motor, "vivo": True, "motivo": "", "respaldo": None}
    otro = "colab" if motor == "groq" else "groq"
    hay_otro = chequeo[otro]()[0]
    return {"motor": motor, "vivo": hay_otro, "motivo": motivo, "respaldo": otro if hay_otro else None}


def _audio_para_groq(audio_path: Path) -> Path:
    """Si el audio pasa el límite de Groq, lo recomprime a mono 16 kHz 32 kbps (alcanza para voz: ~14 MB por hora)."""
    if audio_path.stat().st_size <= GROQ_MAX_BYTES:
        return audio_path
    import subprocess
    destino = audio_path.with_name(f"{audio_path.stem}_groq.mp3")
    if not destino.exists():
        r = subprocess.run(
            ["ffmpeg", "-i", str(audio_path), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k",
             "-v", "error", "-y", str(destino)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if r.returncode != 0:
            destino.unlink(missing_ok=True)
            raise GroqError(f"No se pudo recomprimir el audio para Groq: {r.stderr.strip()[:300]}", reintentable=False)
    if destino.stat().st_size > GROQ_MAX_BYTES:
        raise GroqError(
            f"El audio sigue pasando 25 MB tras recomprimirlo ({destino.stat().st_size / 1e6:.1f} MB): "
            f"usa trozos más cortos o Colab", reintentable=False)
    return destino


def _repartir_palabras(segmentos: list, palabras: list) -> list:
    """Groq devuelve las palabras aparte de los segmentos: cada una va al segmento donde empieza, para que
    _write_word_timings (y palabras.json) quede igual que con Colab."""
    import bisect
    salida = [{"start": s.get("start", 0), "end": s.get("end", 0), "text": s.get("text", ""), "words": []}
              for s in segmentos]
    if not salida:
        return salida
    inicios = [s["start"] for s in salida]
    for w in palabras:
        if "start" not in w or "end" not in w:
            continue
        i = max(bisect.bisect_right(inicios, w["start"]) - 1, 0)
        salida[i]["words"].append({"word": w.get("word", ""), "start": w["start"], "end": w["end"]})
    # CLIP-132: el texto del segmento de Groq a veces corta palabras en la tilde y pierde puntuación y números
    # ("grabaci" por "grabación,", "1" por "1.230"); la lista de palabras viene completa, así que el texto de
    # cada línea se arma con sus palabras. Sin palabras, queda el texto de Groq.
    for seg in salida:
        texto = " ".join(p for p in (w["word"].strip() for w in seg["words"]) if p)
        if texto:
            seg["text"] = texto
    return salida


def _espera_pedida(r, defecto: float) -> float:
    """Segundos que pide esperar Groq en la cabecera retry-after (mínimo 5); `defecto` si no la manda."""
    try:
        return max(5.0, float(r.headers.get("retry-after", "")))
    except ValueError:
        return defecto


def _error_http_groq(r) -> GroqError:
    try:
        detalle = (r.json().get("error") or {}).get("message") or r.text
    except ValueError:
        detalle = r.text
    detalle = (detalle or "").strip()[:400]
    bajo = detalle.lower()
    if r.status_code in (401, 403):
        return GroqError(f"Groq rechazó la llave (HTTP {r.status_code}): revisa GROQ_API_KEY en Configuración",
                         reintentable=False)
    if r.status_code == 429:
        if "per day" in bajo or "(aspd)" in bajo or "(rpd)" in bajo:
            return GroqError(f"Cupo diario de Groq agotado. Detalle: {detalle}",
                             reintentable=False, espera_s=_espera_pedida(r, 3600))
        return GroqError(f"Groq: límite por minuto/hora (HTTP 429), se reintenta. Detalle: {detalle}",
                         espera_s=_espera_pedida(r, 300))
    if r.status_code == 413:
        return GroqError(f"Groq: el audio es demasiado grande (HTTP 413). Detalle: {detalle}", reintentable=False)
    return GroqError(f"Groq respondió con error {r.status_code}: {detalle}",
                     reintentable=_status_reintentable(r.status_code))


def _transcribe_via_groq(audio_path: Path, language: str = "es", timeout: int = 600, modelo: str | None = None) -> dict:
    """
    CLIP-130: transcribe con la API de Groq (Whisper large-v3, tiempos por palabra) y devuelve el mismo
    {"segments": [...con "words"], "language": ...} que Colab. Sin hablantes: Groq no diariza.
    La llave nunca se imprime ni va a los mensajes de error.
    """
    llave = _valor_env("GROQ_API_KEY")
    if not llave:
        raise GroqError("GROQ_API_KEY no configurada en .env — pégala en Configuración → Transcripción",
                        reintentable=False)
    modelo = modelo or _valor_env("GROQ_MODELO") or GROQ_MODELO_DEFECTO
    audio = _audio_para_groq(audio_path)
    print(f"[GROQ] Enviando audio ({audio.stat().st_size / (1024 * 1024):.1f} MB) a Groq ({modelo})...")
    t0 = time.time()
    try:
        with open(audio, "rb") as f:
            r = requests.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {llave}"},
                files={"file": (audio.name, f, "audio/mpeg")},
                data=[("model", modelo), ("language", language), ("response_format", "verbose_json"),
                      ("temperature", "0"),
                      ("timestamp_granularities[]", "segment"), ("timestamp_granularities[]", "word")],
                timeout=timeout,
            )
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
        raise GroqError(f"Groq no respondió ({type(e).__name__}) — se reintenta") from e
    if r.status_code != 200:
        raise _error_http_groq(r)
    data = r.json()
    segmentos = _repartir_palabras(data.get("segments") or [], data.get("words") or [])
    print(f"[GROQ] ✅ {len(segmentos)} segmentos en {time.time() - t0:.1f}s")
    return {"segments": segmentos, "language": language, "motor": "groq", "modelo": modelo}


# ── CLIP-163: Groq combinado y respaldo en la nube (la PC nunca transcribe) ─────────────────────

_VENTANA_S = 6            # tramo en el que se compara lo que captó cada modelo
_MIN_PALABRAS_APOYO = 5   # palabras del modelo de apoyo para creerle un tramo que el principal se saltó
_MAX_RESTO = 0.34         # el principal cuenta como "se lo saltó" si captó como mucho este tanto de esas palabras
ESPERA_MAX_S = 2 * 3600   # tope de espera por cupo dentro de un paso; después queda en error y se reintenta a mano


def _palabras(segmentos: list) -> list[tuple[float, str]]:
    return sorted((w["start"], w["word"].strip().lower()) for s in segmentos for w in s.get("words", [])
                  if "start" in w and w.get("word", "").strip())


def _tramos_saltados(principal: list, apoyo: list) -> list[tuple[int, int]]:
    """Tramos [inicio, fin) donde el principal casi no tiene palabras y el apoyo sí, sin ser una frase en bucle."""
    a, b = _palabras(principal), _palabras(apoyo)
    if not b:
        return []
    tramos: list[tuple[int, int]] = []
    for t in range(int(b[0][0]), int(b[-1][0]) + 1, _VENTANA_S // 2):
        de_apoyo = [w for q, w in b if t <= q < t + _VENTANA_S]
        if len(de_apoyo) < _MIN_PALABRAS_APOYO or len(set(de_apoyo)) < len(de_apoyo) / 2:
            continue
        if sum(t <= q < t + _VENTANA_S for q, _ in a) > _MAX_RESTO * len(de_apoyo):
            continue
        if tramos and t <= tramos[-1][1]:
            tramos[-1] = (tramos[-1][0], t + _VENTANA_S)
        else:
            tramos.append((t, t + _VENTANA_S))
    return tramos


def combinar_segmentos(principal: list, apoyo: list) -> tuple[list, int]:
    """Manda `principal`; en los tramos que se saltó entra `apoyo`. Devuelve (segmentos, segundos rellenados)."""
    tramos = _tramos_saltados(principal, apoyo)
    if not tramos:
        return principal, 0

    def dentro(t: float) -> bool:
        return any(i <= t < f for i, f in tramos)

    salida = []
    for segmentos, quiere_dentro in ((principal, False), (apoyo, True)):
        for s in segmentos:
            palabras = s.get("words", [])
            if not palabras:
                if dentro(s.get("start", 0)) == quiere_dentro:
                    salida.append(s)
                continue
            quedan = [w for w in palabras if dentro(w["start"]) == quiere_dentro]
            if len(quedan) == len(palabras):
                salida.append(s)
            elif quedan:
                salida.append({**s, "start": quedan[0]["start"], "end": quedan[-1]["end"], "words": quedan,
                               "text": " ".join(w["word"].strip() for w in quedan)})
    return sorted(salida, key=lambda s: s.get("start", 0)), sum(f - i for i, f in tramos)


def _transcribe_via_groq_combinado(audio_path: Path, language: str = "es") -> dict:
    """Dos modelos de Groq (cada uno con su cupo) sobre el mismo audio. Si uno falla, sale con el otro."""
    principal = _valor_env("GROQ_MODELO") or GROQ_MODELO_DEFECTO
    apoyo = GROQ_MODELO_APOYO if principal != GROQ_MODELO_APOYO else GROQ_MODELO_DEFECTO
    hechos, fallas = {}, []
    for modelo in (principal, apoyo):
        try:
            hechos[modelo] = _transcribe_via_groq(audio_path, language=language, modelo=modelo)
        except GroqError as e:
            print(f"[GROQ] ⚠ {modelo}: {e}")
            fallas.append(e)
    if not hechos:
        # El que antes se pueda volver a intentar es el que decide cuánto esperar
        raise min(fallas, key=lambda e: (e.espera_s is None, e.espera_s or 0, not e.reintentable))
    if len(hechos) == 1:
        modelo, data = next(iter(hechos.items()))
        return {**data, "nota": f"Groq (solo {modelo}: el otro modelo falló)"}
    segmentos, segundos = combinar_segmentos(hechos[principal]["segments"], hechos[apoyo]["segments"])
    print(f"[GROQ] Combinado: {segundos} s que {principal} se saltó salen de {apoyo}")
    return {**hechos[principal], "segments": segmentos,
            "nota": "Groq combinado" + (f" (+{segundos} s recuperados)" if segundos else "")}


def _un_motor(motor: str, audio_path: Path, language: str) -> dict:
    if motor == "groq":
        return _transcribe_via_groq_combinado(audio_path, language=language)
    vivo, motivo = colab_vivo()
    if not vivo:
        raise ColabError(f"Colab: {motivo}")
    return {"nota": "Colab", **_transcribe_via_colab(audio_path, language=language)}


def transcribir_remoto(audio_path: Path, motor: str | None = None, language: str = "es", dormir=time.sleep) -> dict:
    """
    Transcribe con el motor elegido y, si falla, con el otro. Siempre en la nube: la PC nunca transcribe (decisión del
    operador, CLIP-163). Si no hay ninguno y Groq pidió esperar por el cupo, espera y vuelve a probar los dos hasta
    ESPERA_MAX_S. El resto de fallas las maneja core/pasos.py según `reintentable`.
    Devuelve {"segments", "language", "motor", "nota"}.
    """
    elegido = motor or motor_transcripcion()
    orden = [elegido] + [m for m in MOTORES if m != elegido]
    esperado = 0.0
    while True:
        fallas: dict[str, RuntimeError] = {}
        for m in orden:
            if m != elegido and m == "groq" and not groq_configurado()[0]:
                continue
            try:
                data = _un_motor(m, audio_path, language)
            except (ColabError, GroqError) as e:
                print(f"[TRANSCRIPCION] ⚠ {m}: {e}")
                fallas[m] = e
                continue
            nota = data["nota"]
            if m != elegido:
                nota += f" · respaldo: {str(fallas[elegido])[:160]}"
            return {**data, "motor": m, "nota": nota}

        espera = getattr(fallas.get("groq"), "espera_s", None)
        detalle = " | ".join(f"{m}: {e}" for m, e in fallas.items())
        if espera is None:
            raise type(fallas[elegido])(f"Ningún motor pudo transcribir. {detalle}",
                                        reintentable=any(e.reintentable for e in fallas.values()))
        if esperado + espera > ESPERA_MAX_S:
            raise GroqError(f"Sin cupo de Groq por ahora y sin otro motor: reintenta el paso más tarde. {detalle}",
                            reintentable=False)
        print(f"[TRANSCRIPCION] ⏳ Sin cupo: se vuelve a intentar en {espera / 60:.0f} min")
        dormir(espera)
        esperado += espera


def transcribe_chunk(
    audio_path: Path,
    chunk_dir: Path,
    chunk_id: str,
    offset_segundos: int,
    language: str = "es",
    motor: str | None = None,
    nombres: list | None = None,
) -> tuple[Path, str]:
    """
    Transcribe un fragmento de audio en la nube y ajusta los tiempos con offset_segundos para que reflejen el tiempo
    real en el video original. `nombres`: lista `nombres_transcripcion` del cliente, para corregir cómo se escriben.

    Guarda en chunk_dir: transcripcion_raw.txt, transcripcion_completa.txt (copia para agent2/3) y palabras.json.
    Retorna (transcripcion_completa.txt, nota de con qué motor salió).
    """
    from transcripcion.transcript_cleaner import corregir_nombres

    data = transcribir_remoto(audio_path, motor=motor, language=language)
    etiqueta = f"[{data['motor'].upper()}]"
    segments, corregidos = corregir_nombres(data.get("segments", []), nombres)
    if corregidos:
        print(f"{etiqueta} [{chunk_id}] Nombres corregidos: "
              + ", ".join(f"{k} ×{n}" for k, n in corregidos.items()))

    chunk_dir.mkdir(parents=True, exist_ok=True)
    raw_path   = chunk_dir / "transcripcion_raw.txt"
    word_count = 0
    with open(raw_path, "w", encoding="utf-8") as f:
        for seg in segments:
            real_start = seg.get("start", 0) + offset_segundos
            ts   = f"[{int(real_start // 60):02d}:{int(real_start % 60):02d}]"
            text = seg.get("text", "").strip()
            if not text:
                continue
            speaker = seg.get("speaker")   # solo Colab marca hablantes
            f.write(f'{ts} {speaker}: "{text}"\n' if speaker else f"{ts} {text}\n")
            word_count += len(text.split())

    out_path = chunk_dir / "transcripcion_completa.txt"
    out_path.write_text(raw_path.read_text(encoding="utf-8"), encoding="utf-8")

    # Si el motor no trae "words" por segmento, no hay subtítulos animados para esta sesión: no falla.
    n_palabras_ts = _write_word_timings(segments, chunk_dir / "palabras.json", offset_segundos)
    if n_palabras_ts:
        print(f"{etiqueta} [{chunk_id}] Timestamps por palabra: {n_palabras_ts:,} (palabras.json)")
    print(f"{etiqueta} [{chunk_id}] ✅ {word_count:,} palabras  (offset +{offset_segundos}s)")
    return out_path, data["nota"]
