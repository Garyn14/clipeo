# Manual de edición V3 (pieza 0, CLIP-135)

> Primera versión, 2026-12-16. Es la base de la caja de herramientas del Director de edición (`docs/V3.md`).
> Sale de revisar cuadro a cuadro (1 por segundo) 16 clips de referencia de nuestros nichos. El material descargado
> vive en `stream_data/_v3_referencias/` (ignorado por git) y no entra al repo.

## 1. Muestra

Criterio: los clips con más vistas de las cuentas de clips con mejor desempeño medidas en `investigacion/`
(`videos.jsonl`), dos por cuenta como máximo, más @foresstclips (referencia de "negocios en general").
R05 (@yoluclips19) no se pudo descargar: pide iniciar sesión.

| Ref | Cuenta | Nicho | Vistas | Duración | Tomas | Qué hace |
|---|---|---|---|---|---|---|
| [R01](https://www.tiktok.com/@show.en.ate/video/7484005518139477303) | @show.en.ate | Franco Vidal | 13,9 M | 48 s | ~20 | Producción completa: portada de 3 s, nombre y cargo, subtítulos, círculo rojo, fundido final. |
| [R02](https://www.tiktok.com/@show.en.ate/video/7485059938729938181) | @show.en.ate | Franco Vidal | 4,7 M | 45 s | ~20 | Igual que R01, más etiqueta de lugar ("Santa Clara") y foto grupal de cierre. |
| [R03](https://www.tiktok.com/@clips.vidalpresi8/video/7698758055080529172) | @clips.vidalpresi8 | Franco Vidal | 1,1 M | 19 s | 3 | Frase-opinión fija y montaje de 3 momentos; viñeta oscura. |
| [R04](https://www.tiktok.com/@clips.vidalpresi8/video/7692852746860367111) | @clips.vidalpresi8 | Franco Vidal | 0,9 M | 18 s | 4 | Mini historia: llega → come → vota → selfie, con frase fija. |
| [R06](https://www.tiktok.com/@yoluclips19/video/7690796550070553876) | @yoluclips19 | Tío Yolu | 1,1 M | 59 s | 1 | Sin edición: una cita fija ("Yo lo amo…") y sticker de auspiciador. |
| [R07](https://www.tiktok.com/@fvidalitos.edits/video/7665490257340534034) | @fvidalitos.edits | Franco Vidal | 2,6 M | 26 s | ~5 | Montaje de progresión (pepino → coliflor → piña) con frase fija y emojis. |
| [R08](https://www.tiktok.com/@fvidalitos.edits/video/7667206689082395912) | @fvidalitos.edits | Franco Vidal | 0,7 M | 13 s | 2 | Dos escenas del mismo tema con frase fija. |
| [R09](https://www.tiktok.com/@fvidal.kick/video/7618692108194548999) | @fvidal.kick | Franco Vidal | 2,6 M | 21 s | ~15 | **Recopilación** de jugadas de varios partidos con una frase que las une; gradación de color. |
| [R10](https://www.tiktok.com/@full_showyolu/video/7701923608779574561) | @full_showyolu | Tío Yolu | 1,9 M | 17 s | 1 | Sin edición: titular tipo noticiero (franja roja + franja blanca) y logo de auspiciador. |
| [R11](https://www.tiktok.com/@clips_yoluu/video/7705258998831893780) | @clips_yoluu | Tío Yolu | 0,9 M | 32 s | 1 | Sin edición: frase emotiva arriba ("Ese abrazo vale más que todo 🥹"). |
| [R12](https://www.tiktok.com/@clips_yoluu/video/7700466899590630677) | @clips_yoluu | Tío Yolu | 0,7 M | 91 s | varias | Secuencia larga de un evento con frase fija; sticker de auspiciador. |
| [R13](https://www.tiktok.com/@sendooclips/video/7650386345650605334) | @sendooclips | Fritz | 0,9 M | 16 s | 1 | Horizontal con franjas negras, titular solo los primeros 6 s, marca de agua y crédito de la fuente. |
| [R14](https://www.tiktok.com/@hijitoclips/video/7707503268083027218) | @hijitoclips | Tío Yolu | 1,8 M | 69 s | 1 | **Plantilla de marca**: logo, titular, panel de cámara arriba con sticker, karaoke en mayúsculas con palabra clave en color, cámara principal abajo. |
| [R15](https://www.tiktok.com/@clipsnegociospe/video/7660763865927437575) | @clipsnegociospe | Fritz | 0,4 M | 28 s | 1 | Horizontal con franjas, titular de oferta los primeros 4 s. |
| [R16](https://www.tiktok.com/@foresstclips/video/7719990704482651410) | @foresstclips | Negocios | 34 mil | 53 s | 1 | **Reacción en pantalla dividida**: video original arriba y dos caras reaccionando abajo. |
| [R17](https://www.tiktok.com/@foresstclips/video/7719963528165166354) | @foresstclips | Negocios | 8 mil | 44 s | 1 | Toma única, pregunta-titular los primeros 9 s, marca de agua con llamado a su web. |

## 2. Lo que dicen los datos (incluye lo incómodo)

1. **La edición pesada no es lo que más se repite en lo que más rinde.** Cinco clips de más de 850 mil vistas tienen
   **una sola toma** y solo una frase encima (R06, R10, R11, R13, R14). El contenido y la frase pesan más que
   los efectos. Más edición no se pone por ponerla: cada recurso tiene que **servir al momento**.
2. **Todos llevan una frase o titular encima (16 de 16), y en 10 se queda todo el clip.** No es un título neutro: es la **voz de un fan** que opina o se emociona
   ("Mi alcalde recibiendo sus regalos", "Ese abrazo vale más que todo 🥹", "Cuando en la cancha se olvidan que
   Franquito es alcalde"). Casi siempre es blanca, en negrita, con borde, en el centro o arriba, con 1–2 emojis, .
3. **El montaje de varios momentos está en 8 de 16** y es lo que más nos falta. Los cliperos **comprimen un evento**
   (llegada → acción → remate), arman una **progresión** (cada regalo más grande que el anterior) o una
   **recopilación** con una frase que une (R09: 2,6 M). Nosotros siempre cortamos un solo tramo continuo.
4. **La producción "de equipo" existe y rinde:** R01 y R02 (13,9 M y 4,7 M) son la versión completa: portada con texto
   grande y estilizado, nombre y cargo en un rótulo, etiqueta de lugar, círculo rojo para señalar, subtítulos
   pequeños, 15–25 cortes por minuto y fundido al final. Es el techo de calidad del nicho.
5. **La marca de la cuenta está en 8 de 16:** logo o marca de agua (R13, R14, R16, R17) o sticker del auspiciador
   (R06, R10, R11, R12). Las cuentas grandes se ven como "un medio", no como clips sueltos.
6. **Duraciones:** de 13 a 91 s; la mayoría, 17–35 s.
7. **No revisado todavía:** el audio (música y efectos de sonido). Queda para la siguiente iteración del manual.

## 3. El patrón común (la plantilla base)

Toda pieza de la V3 parte de esta plantilla, que el Director de edición ajusta por momento:

1. **Frase-opinión** con voz de fan, en negrita con borde, centro o arriba, 1–2 emojis, todo el clip (o los primeros
   5–8 s si el clip tiene subtítulos).
2. **Primer segundo con acción**: la primera toma es la más fuerte o es la portada (texto grande sobre la acción).
3. **Montaje cuando el momento lo pide**: si el remate depende de algo que pasó antes, se une con un corte en vez de
   esperar.
4. **Subtítulos** solo cuando lo que se dice es el chiste o la discusión; en mayúsculas y con la palabra clave en color.
5. **Marca del cliente** discreta: logo o @usuario fijo y un estilo de texto propio por cliente.
6. **Cierre limpio**: la última toma es el remate o una imagen que lo resume; nada de cortes a mitad de palabra.

## 4. Caja de herramientas

Frecuencia = en cuántos de los 16 clips aparece.

| Herramienta | Frecuencia | Ejemplos | Regla de uso |
|---|---|---|---|
| Frase-opinión fija todo el clip | 10/16 | R03, R07, R09, R11 | Siempre; la escribe el Juez con voz de fan, no de narrador. |
| Montaje de momentos | 8/16 | R04, R07, R09, R12 | Cuando hay preparación y remate separados, o una progresión. |
| Marca / marca de agua | 8/16 | R13, R14, R16 | Siempre, discreta, por cliente. |
| Viñeta / gradación de color | 4/16 | R03, R07, R09 | Para unificar tomas de distinto origen. |
| Titular solo al inicio | 4/16 | R13, R15, R16, R17 | Cuando el clip tiene subtítulos o la imagen necesita espacio. |
| Horizontal con franjas | 2/16 | R13, R15 | **Evitar**: es lo menos profesional; preferir el encuadre vertical que ya tenemos (Q2). |
| Portada de 3 s | 2/16 | R01, R02 | Clips de evento o de acción, con texto grande estilizado. |
| Rótulo de nombre y cargo | 2/16 | R01, R02 | Cuando aparece alguien que la audiencia no conoce. |
| Señalar (círculo, flecha) | 2/16 | R01, R02 | Cuando el detalle está en un rincón de la imagen. |
| Subtítulos karaoke con palabra en color | 3/16 | R01, R02, R14 | Cuando el diálogo es el contenido. |
| Etiqueta de lugar | 1/16 | R02 | Clips en exteriores o de evento. |
| Plantilla de directo con paneles | 1/16 | R14 | Directos con cámara y escena (ya tenemos `layout_streaming`). |
| Reacción en pantalla dividida | 1/16 | R16 | Formato aparte: reacción de un personaje a otro video. |
| Titular tipo noticiero | 1/16 | R10 | Para "noticias" del universo del cliente. |

## 5. Innovaciones propuestas (nadie del nicho las usa)

Cada una es un experimento medible: la mitad de los clips de una semana con ella, la otra mitad sin ella.

1. **Montaje narrativo desde el directo completo.** Tenemos la transcripción de todo el directo con tiempos por
   palabra; un clipero solo ve lo que alcanza a mirar. El Director busca la **preparación** minutos antes del remate
   y la une. Ningún clipero puede hacerlo a escala.
2. **Foto del susodicho.** Cuando nombran a alguien o algo (un personaje, un producto, un lugar), aparece su foto en
   un recuadro abajo. Sale de una biblioteca por cliente (entidades del contexto) o de un cuadro del mismo video. No
   aparece en ninguna referencia.
3. **Recopilaciones temáticas automáticas.** Con la memoria del nicho y los tipos del Juez, armar "los 5 mejores
   regateos de Fritz" o "Franquito en la cancha" desde nuestros propios clips (R09 muestra que el formato rinde).
4. **"Antes en el directo…"** Una tarjeta de 2 s con el contexto mínimo cuando el momento no se entiende solo.
5. **Rótulo automático de nombre y cargo** (como R01) desde el Agente 0 y las entidades, cada vez que habla alguien
   que no es el dueño del canal.

## 6. Qué cambia en lo que ya tenemos

- **Juez:** su título debe sonar a **frase de fan**, no a titular. Es el ajuste más barato y el de mayor alcance (16/16 llevan frase).
  Se puede probar antes del motor nuevo.
- **Corte:** hoy siempre es un tramo continuo; el montaje (pieza 3) es la brecha más grande frente a las referencias.
- **Marca por cliente** (pieza 2): logo o @usuario y estilo de texto propio.

## 7. Siguiente iteración del manual

- Audio: música y efectos de sonido (requiere escuchar, no solo ver cuadros).
- Ampliar con enlaces que aporte el operador y con cuentas de otros nichos (podcasts, YouTube).
- Cruzar cada herramienta con las vistas cuando la muestra sea mayor (hoy 16 clips no alcanzan para correlacionar).
