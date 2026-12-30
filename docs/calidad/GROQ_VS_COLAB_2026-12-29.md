# Groq frente a Colab, segunda comparación (CLIP-163, 2026-12-29)

> [Líder técnico] · Material local en `data/pruebas/groq_vs_colab_2/` (ignorado por git). Nada se transcribió en la PC.

## Qué cambia respecto a la de diciembre

La anterior medía cuánto se parece Groq a Colab, no cuál acierta. Aquí el juez son los **subtítulos automáticos de YouTube**
de los videos propios, que no salen de ninguno de los dos motores. No son la verdad exacta, pero no favorecen a uno por
diseño. Una palabra cuenta si el juez la dice a ±2 s. F1 combina lo que se capta y lo que se inventa.

## Texto: 11 trozos con los dos modelos de Groq y 115 clips reales

| Motor | F1 del trozo | Habla saltada | Bucles (3 repeticiones) | F1 en clips | Clips con menos del 60 % captado |
|---|---|---|---|---|---|
| Colab | 0,755 | 515 s | 640 | 0,790 | 9 |
| Groq `large-v3` (hoy) | 0,807 | 150 s | 28 | 0,808 | 6 |
| Groq `turbo` | 0,809 | 180 s | 35 | 0,812 | 5 |
| **Groq combinado + nombres** | **0,810** | **65 s** | **14** | **0,821** | **2** |

- Groq supera a Colab en los 11 trozos. El combinado gana en 52 clips, empata en 42 y pierde en 21 (margen de 0,02).
- Los clips se eligieron leyendo el texto de Colab, así que esa parte de la medición favorece a Colab.
- **Combinado:** manda `large-v3`; donde casi no hay palabras y `turbo` sí las tiene, se usa `turbo`. Rescata
  `clip_c003_05` (de 0,35 a 0,80), pero no `clip_c003_03` (0,35; Colab 0,64).

## Nombres (veces que el juez los oye y el motor también)

| Nombre | Colab | Groq hoy | Groq combinado + corrector |
|---|---|---|---|
| Jorgito | 28 de 46 | 23 de 46 | **32 de 46** |
| Yolu | 62 de 149 | 50 de 149 | **93 de 149** |

Groq tal cual escribe **peor** los nombres («jorjito», «matiwazi», «tío Yolo»). El corrector compara por sonido y se ajustó
mirando estos mismos videos: hay que confirmarlo con material nuevo.

## Quién habla

- Groq no marca hablantes.
- Colab sí, pero en 8 trozos con mucho diálogo no marcó **al menos el 44 %** de los 2.603 cambios de voz que marca YouTube
  (margen de ±2,5 s, generoso con Colab). Junta a dos personas bajo la misma etiqueta.
- En los directos, esas etiquetas nunca se convierten en nombres: el paso que lo hace se salta. El nombre sale de que alguien
  lo mencione cerca del clip. Por eso cambiar de motor **no arregla por sí solo** el caso «Jorgito» / «su trabajador».

## Límites

- El juez solo existe para videos de YouTube; no se pudo medir igual en directos de TikTok.
- No se compararon los clips que elegiría cada motor de principio a fin, ni el efecto de no tener etiquetas de voz.

## Recomendación

Groq combinado con corrector de nombres como motor por defecto. Respaldo solo en la nube: el modelo de Groq que responda;
Colab si está encendido; si no, el trozo espera y se reintenta. La identificación de personas va en su propio ticket.
