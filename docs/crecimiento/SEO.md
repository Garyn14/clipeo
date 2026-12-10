# SEO por plataforma

## Cómo funciona hoy

- Cada cliente tiene un bloque `seo_base` en su YAML (`legacy/contexto/nichos/<nicho>.yaml`) con hashtags y buenas
  prácticas por plataforma, investigado en sesión con el skill `seo-refresh` (sin gastar la API). Fechas:
  Franco Vidal 2026-11-21, Tío Yolu 2026-12-02, Tío Fritz (ver el YAML).
- El **título quemado** en el video lo pone el juez (2 líneas, nombrando al personaje); la **descripción y los
  hashtags** los escribe el Agente 3 a partir de ese título y del `seo_base`.
- El mismo texto, con pequeñas adaptaciones, va a TikTok, YouTube Shorts y Facebook Reels.

## Brechas conocidas

1. **Casi el mismo texto en las 3 plataformas**: cada una premia cosas distintas (YouTube busca por palabras del
   título; TikTok por hashtags y retención; Facebook por descripción corta).
2. El crédito **"Fuente: …"** a veces queda antes de un hashtag (orden poco natural).
3. `seo_base` se refresca a mano: si nadie lo pide, envejece (tendencias de 2–3 semanas).

## Qué probar (candidatos a experimento, ver el diagnóstico)

- Títulos de YouTube con la palabra que se busca primero (nombre del creador + tema) vs. el título narrativo actual.
- 3–5 hashtags fijos por cliente + 1–2 de tendencia de la semana, vs. la lista actual.
- Refresco quincenal de `seo_base` dentro de la rutina de crecimiento.
