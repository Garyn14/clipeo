# Manual de edición V3 (pieza 0, CLIP-135)

> Primera versión, 2026-12-16. Es la base de la caja de herramientas del Director de edición (`docs/V3.md`).
> Sale de revisar cuadro a cuadro (1 por segundo) 16 clips de referencia de nuestros nichos. El material descargado
> vive en `stream_data/_v3_referencias/` (ignorado por git) y no entra al repo.

> **Principio del operador (2026-12-16):** una buena edición no necesariamente da más vistas, pero deja la
> sensación de que hay **trabajo y un equipo detrás** del clip. Eso es lo que separa un clip "hecho por IA" de uno
> profesional, y es la meta de V3 aunque la métrica de vistas no se mueva.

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

## 8. Referencia externa: @sinmasquedecir.pe (2026-12-16)

Cuenta propuesta por el operador ("aprender de los mejores"). Es la cuenta oficial de clips de un programa de
streaming peruano de farándula: **no es nuestro nicho ni un clipero independiente**, pero es un equipo profesional
editando conversación en vivo, que es justo nuestro material. Últimos 120 videos: mediana **91 mil** vistas, máximo
**1,9 M**; duración típica de **1 a 2,5 min** (más largos que los nuestros). Muestra: los 12 con más vistas (S01–S12) y
3 por debajo de la mitad de la mediana (S13–S15; S14 no se pudo descargar), revisados con hojas de cuadros.

| Ref | Vistas | Duración |
|---|---|---|
| [S01](https://www.tiktok.com/@sinmasquedecir.pe/video/7719287035957153045) | 1,9 M | 87 s |
| [S02](https://www.tiktok.com/@sinmasquedecir.pe/video/7717807219542084865) | 1,4 M | 128 s |
| [S03](https://www.tiktok.com/@sinmasquedecir.pe/video/7699606794162818325) | 1,0 M | 20 s |
| [S05](https://www.tiktok.com/@sinmasquedecir.pe/video/7719270281201601844) | 645 mil | 63 s |
| [S07](https://www.tiktok.com/@sinmasquedecir.pe/video/7718181579121560852) | 547 mil | 150 s |
| [S13](https://www.tiktok.com/@sinmasquedecir.pe/video/7712928904150830356) | 46 mil | 76 s |

**Patrones (su plantilla, constante en toda la muestra):**

1. **Pantalla partida arriba/abajo.** Arriba quien habla; abajo la reacción del otro, el aludido o una foto del tema.
   En el más visto (S01) arriba la conductora y abajo el invitado escuchando; en S05 abajo la foto de los
   protagonistas del chisme. Nunca un solo plano estático: siempre hay dos caras o una cara + contexto.
2. **Titular en dos niveles los primeros 3–5 s:** línea chica blanca + línea grande **amarilla condensada en
   negrita**, casi siempre como **pregunta** ("¿El CEO de América le bajó el dedo a Ethel y Gisela?", "¿Fernando
   confirma los 35 mil de Said?"). Luego desaparece y entran los subtítulos.
3. **Subtítulos palabra a palabra:** 1–2 palabras en mayúsculas blancas con contorno, centradas en la línea de corte
   entre los dos paneles. Ritmo rápido, nunca una frase entera.
4. **Arranque en montaje:** en los primeros 5–6 s hay 3–5 tomas distintas (la frase gancho, la risa, la reacción,
   el plano general del set), a veces con un **glitch** de transición (S13) o un **insert** de otro programa como
   prueba (S07 muestra a la aludida en otro canal). Después se calma a planos de quien habla.
5. **Marca y cierre:** logo del programa + horario ("LUN A VIE · 10 AM") fijo en la franja media, y **placa final**
   de 2–3 s con el logo y "por nuestro canal". Franja de patrocinador fija (monetizan el clip).
6. **El texto del post** es una afirmación o pregunta con nombres propios + 2 emojis + hashtags con los nombres
   ("Rosángela llama 'don nadie' a sus compañeros 🤯💥").

**Qué separa a los de arriba de los de abajo (con cautela: 3 clips bajos):** los altos abren con una **pregunta
sobre una persona concreta y un conflicto** (quién le bajó el dedo a quién, quién confirma qué); el bajo revisado
(S13) abre con una afirmación sin conflicto ("Entrenamos para el vóley, sale mal…") y una foto promocional abajo.
Coincide con lo que ya mide la memoria del nicho: el conflicto con nombre propio vende.

**Qué tomamos para la caja de herramientas (candidatos para V3, un ticket cada uno bajo CLIP-134).** Cada una se
valida igual que el título de fan: 10 clips en contraste, el operador elige, y solo después se integra al cortador.
Orden: 138 → 139 → 140 → 141 → 142 (139 depende de CLIP-137, emojis en el título).

- **CLIP-138 · Pantalla partida hablante/reacción** como plantilla nueva cuando el clip es conversación de dos (Tío Yolu con
  Jorgito o la Tía Yolu; Franco Vidal con un vecino). Necesita encuadrar dos caras del mismo video (o del video y una
  foto): es la herramienta más visible de "hay un equipo detrás".
- **CLIP-139 · Titular de apertura en dos niveles** (chico + grande amarillo) que cede el paso a los subtítulos; compatible con
  el título de voz de fan (CLIP-136), que pasaría a ser la línea grande.
- **CLIP-140 · Subtítulos de 1–2 palabras** en el centro, en vez de líneas completas.
- **CLIP-141 · Montaje de arranque** de 3–5 tomas del mismo clip (gancho → reacción) antes de la historia lineal.
- **CLIP-142 · Placa final de marca** de 2 s por cliente (logo + "sígueme"), que hoy no tenemos.

No tomamos la franja de patrocinador (no aplica hasta que un cliente lo pida) ni la duración larga (nuestros nichos
rinden en 20–60 s según la memoria).

**Estado CLIP-138 (2026-12-16):** prototipo en `stream_data/_v3_pantalla_partida/` (ignorado por git): 6 de los 10
clips del contraste de títulos tienen dos caras en cuadro y salen en pantalla partida 50/50 con el split-screen que ya
tenía el cortador (`layout_streaming`), con los recortes calculados por detección de caras; los otros 4 no aplican
(una sola persona en cuadro casi todo el clip), lo que ya es un criterio: la herramienta solo va cuando hay dos.
Límite del prototipo: el recorte es fijo por clip y la fuente de los directos es de 640 px de ancho, así que cada panel
se amplía ~3,7×; si la gente se mueve mucho, el panel queda vacío.

**Decisión CLIP-138 (operador, 2026-12-18):** pantalla partida **aprobada solo para fuentes horizontales** (programas,
podcasts, entrevistas como las referencias de TikTok) con dos caras en cuadro. Con fuente vertical (los directos de
TikTok) no se aprovecha: cada panel sale de un recorte chico y ampliado. Para la integración (con OK aparte): aplicar
solo si la fuente es horizontal y hay dos personas; el recorte debe seguir a cada persona.

**Contraste horizontal e integración CLIP-138 (2026-12-21):** con un podcast 16:9 de Fritz Sport (César Cueto),
10 pares en `stream_data/_v3_partida_podcast/`. Lo mejor: los tramos de **montaje con archivo** (conductores arriba,
la jugada abajo: la "imagen que suma contexto"); bien los planos de dos personas. **OK del operador a la
integración.** En el cortador (`edicion_video/partida.py`), solo con fuente horizontal, el clip se parte en tramos
cortados en los cambios de toma:
- **dos personas** en plano abierto → la del centro arriba, la otra abajo;
- **montaje con recuadros** (si el canal tiene plantilla en `config/pantalla_partida.yaml`) → conductores arriba,
  archivo abajo;
- **primer plano** → el encuadre 4:5 de siempre (CLIP-38).
Si lo partido no llega al 30% del clip, el clip sale con el encuadre de siempre. El título de marca va en la costura
entre paneles en los tramos partidos y en su lugar de siempre en el resto. Interruptor en el panel: **Pantalla
partida** (`EDICION_PANTALLA_PARTIDA`, prendida por defecto). La imagen abajo (producto, foto de la persona) es la
pieza 4 del plan V3 (fotos e insertos): CLIP-144.

**Foto abajo, CLIP-144 (operador, 2026-12-22): aprobados los dos modos**, foto todo el clip y foto solo al nombrar el
producto, "usados con cerebro". Suma más cuando el producto casi no se distingue o el encuadre lo corta. La foto tiene
que ser del producto del que se habla en ese momento: si sale antes, confunde. Ante la duda, sin foto. La regla y el
diseño están en `docs/v3/DISENO_HERRAMIENTAS.md` (D9).

**Decisiones del operador (2026-12-18):**
- **CLIP-137 tipografía de marca: aprobada** (Anton en dos niveles, contorno negro, emojis a color, color por cliente;
  rojo para Tío Yolu). Contraste en `stream_data/_v3_tipografia/`.
- **CLIP-139 titular de apertura: aprobado como herramienta opcional.** El título es una herramienta, no una regla:
  por clip se elige **titular todo el clip**, **titular de apertura** (~4 s, grande al centro) o **sin título**.
  Contraste en `stream_data/_v3_apertura/`.
- **CLIP-140 subtítulos de 1–2 palabras: descartado.** No se ven bien en nuestro material (directos con ruido y
  varias voces).
- **CLIP-141 montaje de arranque: en pausa, redefinido como "gancho de resultado".** El montaje de 2–3 tomas rápidas
  no suma (se cortan palabras y uno se pierde). Si se retoma: **una sola toma** de 3–6 s cortada en límites de frase
  que muestre **el desenlace**, solo en clips con desenlace claro y de más de ~45 s. Contrastes en
  `stream_data/_v3_montaje/` y `stream_data/_v3_montaje_largos/`.
- **CLIP-142 marca del cliente: aprobadas dos herramientas opcionales.** (1) **Placa final** de 2,5 s (último cuadro
  difuminado + sello "NANDOCLIPS" + distintivo de la cuenta, en su color + "Síguenos para más"; viene de @sinmasquedecir.pe,
  que es un programa, no un clipero; ojo con la visualización completa). (2) **Marca de agua discreta** fija todo el
  clip, que es lo que usan los cliperos de referencia (8/16). Sin @usuario: el mismo clip va a tres plataformas.
  Nombre y colores según `docs/crecimiento/MARCA.md` (aprobada el 2026-12-19: sin creador ni emoji). Contraste en `stream_data/_v3_placa/`.
