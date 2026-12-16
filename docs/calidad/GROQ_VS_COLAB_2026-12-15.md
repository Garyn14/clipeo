# Groq frente a Colab con trozos reales (CLIP-131, evidencia 1)

> 2026-12-15 · [Analista] · Datos: `stream_data/_experimento_groq/` (local, ignorado por git) · Scripts en la sesión.

## Método

- Se volvieron a transcribir con **Groq** (`whisper-large-v3`, los mismos parámetros que producción) **11 trozos ya
  transcritos con Colab**, sin tocar las sesiones ni gastar Claude.
- Selección (≈ 4,6 h de audio):
  - **Fritz** (5): tienda, regateo, un video de medios y el trozo del clip de 131 mil vistas.
  - **Tío Yolu** (4): videos y directos con varias voces, incluidos los clips de 31 mil y 23 mil vistas.
  - **Franco Vidal** (2).
- Comparación palabra por palabra (alineación de secuencias) y cruce con los **85 clips** aprobados o publicados de esos
  trozos: qué parte de las palabras de cada clip (según Colab) también capta Groq.
- Un caso extra, el mismo trozo procesado completo con cada motor (directo de Tío Yolu del 13/12, 8 min): Groq captó
  873 palabras y Colab 1.121 (−22%).

## Resultados (Groq tal como está en producción)

| Medida | Resultado |
|---|---|
| Palabras Groq / Colab | 33.034 / 33.694 (**0,98**) |
| Habla de Colab que Groq también capta (sin contar los bucles de Colab) | mediana **88%** |
| Tramos que solo capta un motor | solo Colab: 1.943 palabras · solo Groq: 2.501 |
| Bucles (la misma frase en loop) | Colab: 1.055 palabras · Groq: casi ninguno |
| Tiempos por palabra (subtítulos) | desfase típico **0,08 s**; **8%** se mueve más de 1 s |
| Palabras cortadas en la tilde (texto de los segmentos) | 86 (~0,3%); la lista palabra por palabra está bien |
| Alucinaciones típicas de Whisper | 8 segmentos en 4,6 h |
| Tiempo | ~17 s por trozo de 30 min; sin límites de cupo con 4,6 h seguidas |
| Palabras de cada clip que Groq también capta | mediana **90%**; 16 de 85 bajo 80%; 3 bajo 60% |

### Por tipo de contenido

| Contenido | Palabras Groq / Colab | Cobertura | Lectura |
|---|---|---|---|
| Fritz y Franco (una voz principal) | 0,96 – 1,11 | 0,88 – 0,94 | Groq ≈ Colab |
| Tío Yolu (varias voces, bromas cruzadas) | 0,94 – 0,99 | ~0,80 | Groq pierde tramos de diálogo cruzado |

Caso concreto: `clip_c003_05` de `20261202_propio_OmlpAZnxxOw` (4.933 vistas). Groq se saltó la primera mitad, justo el
gancho «¿Permiso yo? Permiso a Dios, compadre».

## Variantes probadas (4 trozos difíciles)

| Variante | Resultado |
|---|---|
| Prompt con el vocabulario del nicho (nombres, lugares) | **Peor.** Whisper se salta tramos largos (el clip de 131 mil cae de 87% a 19%). Descartada. |
| Audio en ventanas de 10 min | Parecido en total (0,95). Recupera algunos tramos (el gancho de `c003_05`) pero pierde otros. No compensa. |

## Lectura

1. En contenido de **una voz** (Fritz, Franco), Groq es equivalente a Colab, más limpio (sin bucles) y los subtítulos
   quedan igual de a tiempo.
2. En contenido de **varias voces** (Tío Yolu), Groq pierde parte del diálogo cruzado, a veces dentro de un clip bueno.
3. **Hablantes:** Groq no los marca. Los agentes pierden las etiquetas de turno. El Agente 0 ya se saltaba en todos
   los directos de Tío Yolu con Colab (no traen `metadata.json`).
4. **Operación:** Groq no requiere levantar nada, tarda ~17 s por trozo y no cae; Colab depende del notebook y del túnel.

## Pendiente

- Arreglar las palabras cortadas en la tilde: armar el texto de cada línea a partir de la lista palabra por palabra.
- Decidir el motor por defecto (opciones en la conversación con el operador).
- Medir la respuesta de la audiencia de los clips de material transcrito con Groq frente a los de Colab, cuando haya
  publicados de ambos.

## Ronda 2: relleno de huecos y audio limpio (21 trozos, ~10 h, 152 clips)

Muestra: los 11 trozos de la ronda 1 más 10 nuevos (7 de Tío Yolu). Medición por tiempo: una palabra de Colab cuenta
como cubierta si Groq dice la misma palabra a ±1,5 s.

| Variante | Cobertura mediana | Habla saltada | Clips: mediana / <80% / <60% | Palabras añadidas que Colab confirma |
|---|---|---|---|---|
| Groq tal cual | 0,810 | 22 min | 0,87 / 44 / 9 | — |
| **Relleno de huecos** (segunda pasada solo en tramos saltados) | 0,814 | 13 min | 0,87 / 43 / 8 | 34% de 1.223 |
| Audio limpio (filtro de voz) | 0,781 | 21 min | 0,86 / 54 / 14 | — |
| Audio limpio + relleno | 0,785 | 12 min | 0,87 / 52 / 12 | 42% de 1.530 |

Por cliente (Groq tal cual → relleno): Franco 0,856 → 0,858 · Fritz 0,868 → 0,869 · Tío Yolu 0,767 → 0,773.

### Lectura de la ronda 2

1. **El audio limpio empeora** en todos los clientes. Descartado.
2. **El relleno recupera habla saltada** (de 22 a 13 min en ~10 h) y rescata casos puntuales: el gancho del
   `clip_c003_05` (4.933 vistas) pasa de 0,32 a 0,85. Pero **mete ruido**: de 64 tramos recuperados (≥4 palabras),
   39 no coinciden con Colab. Algunos son habla de fondo real que Colab tampoco tomó; otros son inventos
   («y y y y y y», un rezo, frases sin sentido). En el resto de clips no cambia nada.
3. **La medición exagera la pérdida de Groq.** Revisados a mano los clips con más vistas y recall bajo
   (`clip_c003_02` 31.600 vistas en 0,49; `c003_01` 0,64; `c003_04` 0,62): el texto de Groq es **igual o mejor** que el de
   Colab. Las diferencias son de forma: escribe números en cifras («50.000» frente a «cincuenta mil»), acierta
   nombres que Colab confunde («Tío Yolu» frente a «tío yo») y frases mal oídas por Colab («Alabado sea el Señor»
   frente a «a la parada del señor»).
4. **Cupo de Groq:** con ~24 h de audio procesadas hoy (rondas 1 y 2) apareció el límite del plan gratis. El script esperó
   unos 14 min cada vez y siguió. Con el volumen normal de producción no se alcanzaría, pero el relleno suma una
   segunda llamada por trozo.

### Conclusión

Groq tal cual ya está **a la par** de Colab en el texto que importa para los clips. La pérdida real se concentra en
tramos saltados de diálogo cruzado (Tío Yolu). El relleno los recupera a costa de ruido; si se implementa, debe ir
con filtro (solo tramos donde Groq estiró palabras y con confianza alta) y como opción, no por defecto.
