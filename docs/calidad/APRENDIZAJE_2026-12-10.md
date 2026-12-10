# Aprendizaje Q5 · 2026-12-10 (CLIP-119)

Ciclo de aprendizaje con lo publicado por Clipeo. **Base:** nuestros clips publicados, con al menos 3 días. **Pista:** una muestra chica de clips externos, para detectar tipos de momento nuevos. Si las dos fuentes se contradicen, mandan nuestros clips.

- **Herramientas:** `investigacion.medir_publicados` (yt-dlp, métricas públicas) y `investigacion.recolectar` (cuentas externas, 30 videos por cuenta).
- **Outlier:** vistas del clip ÷ mediana de la plataforma (nuestros clips) o de la cuenta (externos).

## Fritz (zapatillas_peru): 53 clips medidos

| Plataforma | Clips | Mediana | Total de vistas |
|---|---|---|---|
| YouTube | 41 | 172 | 29.860 |
| TikTok | 12 | 858 | 153.981 |

En TikTok solo se midieron 12 de los 58 clips publicados, porque el enlace automático lee solo los últimos 30 videos del perfil.

| Corte | Resultado (YouTube salvo que se indique) |
|---|---|
| Tipo de momento | `producto_y_precio` 6,2x (n=14) · "ninguno" 1,6x (n=13; incluye el mejor clip, 42,8x, una explicación de producto) · `medios_y_polemica` 0,2x (n=5) · `jefe_y_trabajadores` 0,2x (n=6; en TikTok dio el mejor clip, 131 mil vistas) |
| Duración | 30–45 s 1,5x (n=23) · 45–60 s 0,4x (n=11) · más de 60 s 6,1x (n=5) · menos de 30 s, n=2 (no concluyente) |
| Estilo de título | contorno 5,0x (n=23) · caja 0,8x (n=12) |
| Material de medios | 0,1x (4 de 4 bajo lo normal) |
| Fuerza del juez | 6–7 → 0,4x · ≤ 5 → 1,6x: la fuerza no predijo las vistas |

### Cambios aprobados por el operador (CLIP-119)

Los experimentos se vuelven a medir alrededor del **2026-12-31**.

1. **`producto_y_precio` pasa a ser el tipo principal** e incluye "explicar un producto con algo que lo distingue". También se ajustó la regla general del juez para que, en ese caso, mande la memoria del nicho.
2. **`medios_y_polemica` pasa a experimento.**
3. **Título con contorno fijo para Fritz** (`estilo_titulo: contorno` en la memoria, que lee el cortador) y **duración objetivo de 30 a 45 s**.
4. **Tipo nuevo `regateo_y_picardia`** (experimento, propuesto por el operador): Fritz regatea con viveza y el otro reacciona. Hasta ahora esos momentos caían en "ninguno" o se repartían entre otros tipos.
5. **Fórmula de título con picardía** (experimento): primero el conflicto o la reacción del otro, con un verbo fuerte, y Fritz como el que pierde o el culpable. La exageración tiene que estar anclada en algo que sí pasa en el clip. Ejemplo: "Chino bota al tío Fritz por regateador 😂".

## Tío Yolu: 25 clips medidos, todavía sin cambios

- **TikTok** (10 clips, mediana 526): los mejores son "le ofrece un carro a su trabajador" (18x) y "defiende ser cachudo" (15,8x). Los de menos de 30 s rindieron 0,1x (n=4), pero es solo una pista.
- **YouTube** (15 clips, mediana **18 vistas**): el canal casi no tiene distribución. Es un tema de crecimiento, no de memoria.
- Se vuelve a medir en 2 semanas.

## Muestra externa (solo pistas)

- **Universo Yolu:** lo que más pega son los propios videos de @elmatiwasi1, que superan las 300 mil vistas. Vienen sin texto: para saber qué momentos son hay que verlos o transcribirlos.
- **Negocios en general:** @zeclips_0, clipero de Maykol Show, pega con clips de 11 a 14 s (55 mil vistas, 15,6x).

## Huecos de la medición (pendientes)

- **TikTok · Fritz:** el enlace automático (`enlazar_tiktok.listar_perfil`, n=30) deja fuera la mayoría de los publicados.
- **Cuentas externas que yt-dlp ya no puede leer** ("Unable to extract secondary user ID"): emprende.con.yolu/emprendeyolu, yoluclips19, almanegraclips, babynathsclips1, tusaliadosparaelexito, brayanclip10 y davidclipsx. Hay que revisarlas en `cuentas.yaml`.
