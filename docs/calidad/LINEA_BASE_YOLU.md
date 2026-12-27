# Línea base de calidad: Tío Yolu

> 2026-12-27 · CLIP-158 · 43 casos, 3 corridas, `claude_cli`. Punto de comparación para cualquier cambio del juez en Yolu.

## Corrección y ejemplos propios (CLIP-159, 2026-12-27)

**La primera medición salió favorecida:** la memoria citaba, con sus vistas, 7 clips que también eran casos. Ahora, al evaluar
un caso, se borra lo que habla de él (`evaluacion/casos/tio_yolu.pistas.yaml`). **La línea base válida es la columna «sin».**

| Métrica (media de 3 corridas, mín–máx) | Sin ejemplos | Con ejemplos |
|---|---|---|
| Acierto | 0,54 (0,47–0,58) | **0,60** (0,54–0,63) |
| Precisión | 0,57 (0,52–0,62) | **0,66** (0,58–0,70) |
| Recall | **0,67** (0,63–0,71) | 0,60 (0,58–0,63) |

| Grupo (decisión de la mayoría) | Casos | Publica sin | Publica con |
|---|---|---|---|
| Rindieron ≥ 2 veces la mediana | 12 | 7 | 7 |
| Aprobados sin medir | 12 | 9 | 7 |
| Rindieron ≤ 0,5 de la mediana | 8 | 7 | **3** |
| Descartados porque el momento no servía | 11 | 5 | 4 |

- Los ejemplos son 10 clips propios (3 que rindieron y 7 que no) con el motivo aprobado por el operador:
  `legacy/investigacion/tio_yolu/ejemplos_propios.yaml`. Borrar ese archivo lo desactiva.
- Evita 4 de los 7 flojos que publicaba, sin perder ninguno de los que rindieron. A cambio rechaza 2 aprobados, aún sin
  resultado en TikTok (`ti-corr-126`, `ti-corr-190`).
- **Cautela:** los rangos de las corridas se solapan, y los 4 flojos que evita se parecen a otro ejemplo de la lista (la ley
  del robo, el stock). La prueba real son los clips nuevos: revisar con la medición automática a las 2–3 semanas.

## Primera medición (CLIP-158, favorecida)

| Métrica | Media (mín–máx) | Lectura |
|---|---|---|
| Acierto | 0,61 (0,56–0,65) | Decide bien 6 de cada 10 |
| Recall | 0,79 (0,75–0,83) | De los buenos, publica 8 de cada 10 |
| Precisión | 0,62 (0,58–0,66) | De lo que publica, 4 de cada 10 no debían ir |

Por grupo, con la decisión que se repite en al menos 2 de las 3 corridas:

| Grupo | Casos | El juez publica | Fuerza media |
|---|---|---|---|
| Rindieron ≥ 2 veces la mediana en TikTok | 12 | 10 | 5,0 |
| Aprobados sin medir | 12 | 9 | 4,5 |
| Rindieron ≤ 0,5 de la mediana | 8 | **7** | 4,5 |
| Descartados porque el momento no servía | 11 | 5 | 3,7 |

## Qué se aprende

- **No se le escapan muchos buenos.** Es lo contrario de la primera línea base de Fritz (recall 0,25).
- **No reconoce los que no van a rendir.** En varios justifica la fuerza con que «el editor ya aprobó clips parecidos»: ve
  las aprobaciones, no las vistas.
- **Presumir stock o desmentir las cajas y almacenes vacíos rindió poco:** 3 de los 8 flojos (0,08 a 0,16 veces la mediana).
  Un cuarto es de presumir seguidores (0,39). Son pocos casos: es una pista, no una regla.
- **Subir el umbral de fuerza de 4 a 5 no conviene por sí solo:** quita 5 malos de 11, pero también 5 buenos de 19.
- 5 de 43 casos cambian de decisión entre corridas: medir siempre con 3.

## Límites

- Son pocos casos y todos pasaron antes por el juez: sirve para comparar versiones, no como porcentaje exacto.
- Las vistas dependen también de la hora, el título y la edición, no solo del momento.
- La muestra de cuentas ajenas (`muestra.jsonl`) no entra: sus transcripciones ya no están en la PC.
- Después de medir se ocultaron unos datos personales más en 2 casos; no cambia lo que se juzga.
- Se usó la memoria y las correcciones de la PC del 2026-12-27. El detalle queda en `data/evaluacion/` (local).
- **Para la siguiente entrega:** un clip que se use como ejemplo para el juez debe quitarse del prompt al evaluar ese mismo
  caso; si no, el juez vería la respuesta.
