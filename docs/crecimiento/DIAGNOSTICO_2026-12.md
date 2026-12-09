# Diagnóstico de crecimiento · 2026-12-09

Primer diagnóstico del rol [Crecimiento] (CLIP-115). Datos: fotos de Negocio del 2026-12-09 (lectura pública de TikTok y
YouTube con yt-dlp) y la base de publicación. **Facebook todavía no se mide** (Negocio no lo lee) y **los seguidores
tampoco** (CLIP-75): son las dos brechas de datos principales.

## 1. Cifras por cuenta

| Cliente | Plataforma | Videos (Clipeo) | Vistas totales | Mediana | Últimos 7 d: videos · vistas · mediana |
|---|---|---|---|---|---|
| Tío Fritz | TikTok @nandoclips93 | 104 (12) | 3.578.055 | 2.657 | 23 · 96.667 · 797 |
| Tío Fritz | YouTube NandoClips👟 | 61 (52) | 32.797 | 64 | 32 · 26.795 · **725** |
| Franco Vidal | TikTok @nandoclips76 | 38 (11) | 34.472 | 578 | 9 · 4.901 · 455 |
| Franco Vidal | YouTube NandoClips Vidal | 13 (13) | 15.817 | **1.313** | 8 · 9.331 · 1.334 |
| Tío Yolu | TikTok @nandoclips08 | 20 (18) | 96.142 | **1.798** | 20 · 96.142 · 1.798 |
| Tío Yolu | YouTube nandoClips 🔴 | 26 (26) | 847 | **13** | 26 · 847 · 13 |

Publicado en los últimos 30 días: Fritz 45 TikTok / 46 YouTube / 22 Facebook; Yolu 24 / 26 / 21; **Franco 13 / 13 / 5**.
En cola (AWS): Fritz y Yolu ~25–38 por plataforma; **Franco sin cola**.

## 2. Hallazgos

1. **YouTube · Tío Fritz despegó esta semana con títulos de búsqueda.** La mediana de los últimos 7 días es 725, contra
   167 en los 30 días (×4). Los 3 más vistos tienen títulos tipo **buscador**: *"T-Rex waterproof: Tío Fritz y su marca
   propia"* (7.289), *"Zapatillas mayoristas Perú: precios de Fritz"* (2.656), *"F50 de Messi: precio retail vs
   mayorista"* (1.573).
2. **En YouTube · Fritz los clips cortos rinden mucho más:** en 30 días, los de menos de 30 s tienen mediana **1.131**
   y los de 45 s o más, **62**. En TikTok la duración casi no cambia nada (813 vs 880).
3. **YouTube · Tío Yolu está muerto:** 26 Shorts con mediana **13 vistas**, mientras su TikTok tiene mediana **1.798**
   y picos de 28.200. Es el mismo contenido: el problema es el canal (títulos narrativos con emoji, sin palabras de
   búsqueda; canal nuevo sin tracción).
4. **TikTok · Fritz rinde menos que antes de Clipeo:** mediana histórica 2.657, últimos 30 días 813. Sus 3 videos más
   vistos de siempre (530.200, 325.200 y 290.200) son de julio, con hashtags de **medios y polémica** (#magaly,
   #panorama, #impacto). Coincide con el refinamiento de memoria de diciembre: la palanca es el material de
   **medios/polémica**, no el stream de ventas.
5. **Franco Vidal: la mejor constancia está en YouTube** (mediana 1.313, todos los videos entre 1.000 y 1.900: el tema
   político se busca), pero **no tiene cola**: lleva 5 Reels en un mes y ninguno programado.
6. **La marca está dispersa:** "NandoClips" con 5 escrituras distintas y sin decir de qué creador es cada cuenta (ver
   [`MARCA.md`](MARCA.md)).
7. **Monetización lejana pero medible:** en YouTube hace falta 1.000 suscriptores + 10 M de vistas de Shorts en 90 días
   (verificado, Perú disponible). Hoy la mejor cuenta (Fritz) suma ~33 mil vistas en total. TikTok y Facebook: los
   requisitos y la disponibilidad en Perú **se verifican en la propia cuenta** ([`MONETIZACION.md`](MONETIZACION.md)).
8. **Comercial:** el prospecto cliente 4 (tienda mayorista) recibió la propuesta el 2026-12-05; **no hay seguimiento
   registrado** desde entonces.

## 3. Oportunidades priorizadas (propuestas de experimento)

| # | Oportunidad | Experimento propuesto | Métrica | Esfuerzo |
|---|---|---|---|---|
| 1 | Títulos de búsqueda en YouTube (hallazgos 1 y 3) | 2 semanas: títulos de YouTube con *creador + tema buscable* (p. ej. "Tío Yolu: …") en **Tío Yolu y Franco**, manteniendo Fritz como está | Mediana de vistas de YouTube a 7 días vs. las 2 semanas previas | Bajo (cambio en el texto que genera el Agente 3 para YouTube) |
| 2 | Clips cortos en YouTube (hallazgo 2) | 2 semanas: en YouTube de Fritz publicar primero los clips de menos de 30 s (reordenar la cola) | Mediana < 30 s vs ≥ 45 s | Bajo (reordenar cola) |
| 3 | Medios/polémica para TikTok · Fritz (hallazgo 4) | 2 semanas: al menos 1 de cada 4 clips diarios de TikTok de Fritz de medios/polémica (buscar en Fuentes los noticieros) | Mediana de TikTok vs. últimos 30 días (813) | Medio (requiere material de medios) |
| 4 | Revivir YouTube · Tío Yolu (hallazgo 3) | Con la 1: además, nombre, descripción y banner del canal; si en 2 semanas sigue < 50 de mediana, evaluar pausarlo y redirigir el tope a TikTok | Mediana del canal | Bajo |
| 5 | Unificar la marca (hallazgo 6) | Nombres `NandoClips · <Creador>`, bio base y foto en las 9 (perfil CLIPEO, autorizado) | Perfiles completos 9/9; seguidores a 30 días | Medio (una tarde) |
| 6 | Seguimiento del cliente 4 (hallazgo 8) | Mensaje de seguimiento en borrador para que el operador lo envíe; ticket `comercial` con fecha | Respuesta | Bajo |
| 7 | Franco sin cola (hallazgo 5) | Procesar material nuevo de Franco (Fuentes) priorizando lo que va a YouTube | Cola ≥ 7 días | Medio (decisión de negocio del operador) |

## 4. Brechas de datos (tickets propuestos)

- **Seguidores por cuenta** (CLIP-75, en espera): sin seguidores no se mide la monetización ni el efecto de la marca.
- **Medir Facebook en Negocio**: hoy los Reels no tienen métricas en Clipeo (la API de Meta ya está conectada).
- **Revisar monetización en TikTok Studio y en el Panel profesional de Meta** (lectura con el perfil CLIPEO).

## 5. Siguiente paso

El operador elige qué experimentos arrancar y qué tickets crear. Lo de cuentas (marca, perfiles) se hace con la
autorización permanente y se anota en [`BITACORA.md`](BITACORA.md); los mensajes al prospecto los envía el operador.
