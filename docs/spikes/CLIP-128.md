# CLIP-128 · Spike: transcripción desacoplada de Colab, a costo 0

**Fecha:** 2026-12-13 · **Rol:** [Líder técnico] · **Estado:** terminado, pendiente de decisión del operador.

## Problema
Hoy la transcripción depende de **Google Colab** (WhisperX `medium` en GPU, servidor `legacy/colab/servidor.py`), levantado a mano con un túnel:
- la URL cambia y hay que copiarla a `COLAB_TRANSCRIBE_URL`;
- si el túnel se cae, el paso `transcripcion` falla (2026-12-10, chunks 2 y 3 de `20261210_propio_eNvl_O5RVQc`);
- desde el 2026-12-12 lo levanta el operador, así que **sin él no se procesa nada**, ni siquiera los directos que avisa la vigía de AWS.

## Volumen real (últimos 30 días)
| Medida | Valor |
|---|---|
| Sesiones procesadas | 30 |
| Audio total | **15,9 h** (≈ 32 min por día de promedio) |
| Días con proceso | 13 |
| Pico en un día | **3,1 h** |
| Tamaño de un trozo de 21 min (mp3) | 17 MB |

## Opciones evaluadas
| Opción | Gratis | ¿Alcanza? | Depende del operador | Velocidad (21 min de audio) | Tiempos por palabra |
|---|---|---|---|---|---|
| **1. Groq API** (`whisper-large-v3` / `-turbo`) | ~8 h de audio por día y 2 h por hora, 2.000 pedidos por día, archivos ≤ 25 MB (sin tarjeta) | **Sí:** el pico es 3,1 h | **No** (solo la llave, una vez) | **≈ 7–9 s** | Sí (`verbose_json` + `timestamp_granularities[]=word`) |
| **2. Kaggle como worker** | ~30 h de GPU por semana; se lanza por CLI (`kaggle kernels push`) | Sí | No (llave una vez) | Como Colab, más ~1–2 min de arranque | Sí (mismo WhisperX) |
| 3. Hugging Face ZeroGPU | 5 min de GPU por día, pocas ejecuciones | **No** | No | — | — |
| **4. CPU local** (faster-whisper, i7-1065G7) | Sí, sin límite | Sí, pero lento | No, aunque ocupa la PC | `small`: ~9 min · `medium`: **~32 min** | Sí |
| 5. Colab actual | Cupo diario de GPU | Sí | **Sí** (levantarlo y el túnel) | ~2–3 min | Sí (alineado con WhisperX) |

Colab o Kaggle con cola _pull_ (ADR-011) quita el túnel, pero no el arranque. Kaggle sí se puede arrancar por CLI sin intervención; Colab no.

## Pruebas reales (mismo audio: directo de Fritz, `20261201_propio_d8b05e85…`, chunk 1)
**Tramo de 3 min (300–480 s), comparado con Colab:**

| Motor | Tiempo | Palabras (Colab: 316) | Diferencia de texto con Colab* |
|---|---|---|---|
| Groq `whisper-large-v3` | **1,8 s** | 285 | **30 %** |
| Groq `whisper-large-v3-turbo` | 1,7 s | 341 | 34 % |
| CPU `small` | 84 s | 356 | 38 % |
| CPU `medium` | 268 s | 369 | 43 % |
| CPU `base` | 80 s | 327 | 53 % |

\* Es la diferencia de palabras (WER) contra Colab, **no** un error contra la verdad: el audio de directo es ruidoso y Colab también se equivoca. Sirve para comparar opciones entre sí. Leído a mano, el texto de Groq `large-v3` es el más limpio (por ejemplo: "tío Charla, por favor… cómo han quedado las zapatillas… gentita linda").

**Trozo completo (21 min, 17 MB) con Groq:** HTTP 200 en **8,6 s**, sin pasar el límite de 25 MB.

**Tiempos por palabra contra Colab**, en tramos donde coinciden ≥ 5 palabras seguidas:

| Fuente de los tiempos | Mediana | p90 | > 1 s |
|---|---|---|---|
| Groq `large-v3` (nativos) | 0,10 s | 3,35 s | 19 % |
| Groq `turbo` (nativos) | 0,11 s | 2,60 s | 16 % |
| Texto de Groq + alineación WhisperX en CPU (217 s) | 0,03 s | 2,77 s | 20 % |

La mayoría de las palabras coincide con Colab al décimo de segundo. Hay un ~20 % que difiere en más de 1 s, **incluso alineando con el mismo WhisperX que usa Colab**: la diferencia viene de cómo cada motor parte los segmentos en el audio ruidoso, no de Groq en sí. Sin una transcripción "verdadera" no se puede decir cuál de los dos acierta. **Eso se valida en la implementación, viendo clips reales** (ver abajo).

Consumo del cupo de Groq en las pruebas: ≈ 5.500 s de audio, de los 28.800 del día.

## Riesgos
- **Límites de Groq:** las cifras oficiales no coinciden entre fuentes. Lo verificado en las cabeceras es 2.000 pedidos por día. Si un día se pasa el cupo, entra el respaldo.
- **Privacidad:** el audio sale a un tercero (Groq). Son directos y videos públicos, así que el riesgo es bajo, pero queda anotado.
- **Dependencia de un proveedor gratuito:** puede cambiar sus condiciones. Por eso se mantiene una cascada con respaldo.
- **Tiempos por palabra:** ver la nota de arriba. Afecta el corte fino y los subtítulos (CLIP-126).

## Recomendación
**Cascada (ADR-011), en este orden:**
1. **Principal: Groq `whisper-large-v3`.** Gratis, unos segundos por trozo, sin intervención del operador. Con `turbo` como alternativa si `large-v3` se queda sin cupo.
2. **Respaldo automático: CPU local `small`** (~9 min por trozo de 21 min), si Groq falla o se agota. No depende de nadie y ya está instalado.
3. **Colab** queda como opción manual para casos especiales, por ejemplo reprocesar con más calidad. Kaggle se evalúa solo si la cascada no alcanza.

**Implementación sugerida (otro ticket, con OK del operador):**
- proveedor `groq` en `legacy/transcripcion/video_transcriber.py`, con la llave en `GROQ_API_KEY` (`.env`, nunca en logs);
- mismo formato de salida (`segments` + `palabras.json`);
- recomprimir el audio a mono 16 kHz si un trozo pasa de 25 MB;
- **validación antes de cambiar por defecto:** procesar 2–3 sesiones con Groq y con Colab y comparar los clips cortados (inicio, fin, títulos) viéndolos;
- medir en "Negocio" que la calidad de los clips no baje.

## Fuentes (consultadas el 2026-12-13)
- [Groq — Rate limits](https://console.groq.com/docs/rate-limits) · [Groq — Speech to text](https://console.groq.com/docs/speech-to-text) · [Groq — Word-level timestamping](https://groq.com/build-fast-with-word-level-timestamping/)
- [Comparativa de APIs gratuitas de Whisper](https://dev.to/build996/free-whisper-api-groq-deepgram-assemblyai-compared-562m)
- [Hugging Face — ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu)
- [NVIDIA — Kaggle y las GPU gratis](https://developer.nvidia.com/blog/how-kaggle-makes-gpus-accessible-to-5-million-data-scientists/)
