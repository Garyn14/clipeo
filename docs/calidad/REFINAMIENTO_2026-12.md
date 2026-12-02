# Refinamiento de memoria con evidencia · diciembre 2026 (CLIP-96 Fritz, CLIP-97 Franco)

> [Analista] 2026-12-02. Regla del operador: **mejorar, nunca empeorar**. Épica Q5 (CLIP-10). Datos medidos el mismo
> día desde la web (yt-dlp, solo lectura) más las revisiones del panel.

## Tío Fritz (CLIP-96)

### Evidencia

**Audiencia — @nandoclips93 (82 videos, mediana 3.700 vistas):**

| Época | Videos | Mediana de vistas | Con 10.000+ |
|---|---|---|---|
| Jun–jul 2026 (antes de Clipeo) | 65 | 5.300–6.700 | 25 |
| Oct 2026 | 9 | 3.800 | 3 |
| Nov–dic 2026 (con Clipeo) | 8 | ~700 | 0 |

- Lo que más rinde: Fritz en TV y en polémica (Panorama, Magaly: 200.000–300.000) y la rivalidad con Yolu (hasta
  530.000). Coincide con la memoria (`medios_y_polemica`, mediana 51x).
- Duración: 50–70 s mediana 13.000 vs 35–50 s 1.600 (mezclado con el tema: los segmentos de TV son más largos).

**Lo que aprobamos (103 aprobados, 21 descartes):** 36 `producto_y_precio`, 23 `ninguno` (57 %), solo 8
`medios_y_polemica`. Descartes: sobre todo "repetido de otra sesión" (ya cubierto por CLIP-82), "título muy sano, falta
la picardía", "el título no describe el clip", "sin contexto", "no clipeable" (enfermedad de un familiar).

**Volumen:** desde el 10-10 llegaron 26 borradores a TikTok (~0,5/día) y quedan 66 en cola; los horarios se pierden
con la PC apagada. En jul se publicaban ~1,5/día.

### Validación (antes de aplicar)

- **Memoria candidata** (re-juicio de la sesión del 1-12 con más descartes, sin las correcciones de esa sesión para
  que el juez no vea las respuestas): **neutra** — mismas recomendaciones; baja 1 punto la fuerza de 2 clips de precio y
  tipifica 2 que quedaban "ninguno". Sin regresiones.
- **Umbral de viralidad** (simulado sobre las 124 revisiones con nota del juez):

| Regla | Aprobados que sigue recomendando | Descartes que sigue recomendando |
|---|---|---|
| fuerza ≥ 3 (antes) | 103/103 | 21/21 |
| **fuerza ≥ 4 (ahora)** | **85/103** | **14/21** |
| fuerza ≥ 5 | 65/103 | 10/21 |

  Con 4 se filtra el doble de descartes (33 %) que de aprobados (17 %, casi todos "ninguno"). La nota comercial
  (umbral 6) no cambia nada al subirla a 7 u 8: queda igual.

### Aplicado (OK del operador 2026-12-02)

1. `investigacion/zapatillas_peru/referencias.yaml`: hallazgos `titulo_con_picardia_y_fiel` y
   `cuenta_propia_diciembre_2026` ("ninguno" no pasa de fuerza 3; precio solo con cifra de X a Y y algo en juego) y en
   `lo_que_no_funciona` los temas personales delicados y los repetidos.
2. `contexto/nichos/zapatillas_peru.yaml`: `juez.umbral_fuerza` de 3 a 4.

### Fuera de la memoria (lo que más pesa)

- **Volumen y constancia:** que los borradores salgan a su hora (spike de despliegue CLIP-87, en stand by, o dejar la
  PC encendida en los horarios).
- **Material:** más polémica y TV (canales de medios de CLIP-94 y la búsqueda por palabra clave que hace el operador).

**Cómo medir si mejoró:** volver a correr `python -m investigacion.medir_publicados zapatillas_peru` y leer la cuenta
dentro de 3–4 semanas; comparar la mediana de lo publicado desde hoy contra ~700.

## Franco Vidal (CLIP-97)

- @nandoclips76: 6 videos en la época de Clipeo, mediana 591 vistas — igual que los pilotos de jun–jul (556–591).
- 24 revisiones (21 aprobados, 3 descartes); el problema principal (momentos repetidos de "35 millones") ya lo
  resuelve CLIP-82.
- **Sin cambios:** con este volumen no hay evidencia para tocar la memoria sin riesgo de empeorarla. Repetir el
  análisis con ~30 clips publicados.
