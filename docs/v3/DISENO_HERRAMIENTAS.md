# Diseño técnico: las herramientas de marca en el cortador (CLIP-137, 138, 139 y 142)

> [Líder técnico] · 2026-12-19 · **Pasos 1 a 5 desarrollados el 2026-12-18; esperan el OK de la demo.**
> Validación previa con contrastes: `docs/v3/MANUAL_EDICION.md`. Nombres y colores: `docs/crecimiento/MARCA.md`.

## 1. Qué cambia para el operador

- Los clips nuevos de **Vacilón** salen con la tipografía de marca, emojis a color y marca de agua.
- La **placa final** está construida pero **apagada** hasta el OK del operador (2026-12-18).
- En **Configuración → Herramientas de edición** hay un interruptor por herramienta.
- En **Revisión**, al editar un clip, se elige cómo va el **título**: todo el clip, solo al inicio o sin título.
- Un nicho **sin marca configurada** (hoy, Franco) se corta exactamente como hasta ahora.

### Cómo se decide qué lleva un clip

| Filtro | Dónde se decide | Ejemplo |
|---|---|---|
| 1. ¿El nicho tiene marca activa? | `legacy/config/marcas.yaml` | Yolu sí; Fritz después del 2026-12-31; Franco no |
| 2. ¿La herramienta está prendida? | Configuración → Herramientas de edición (se relee en cada clip) | Título sí, marca de agua sí, placa no |
| 3. ¿El clip la admite? | Regla fija del código | Sin placa si el clip pasaría de 90 s |
| 4. ¿Qué quiere el operador en este clip? | Revisión → Editar | Título solo al inicio, o sin título |

Por defecto el título va como lo haya marcado el paso de copy (`estilo_texto`; normalmente, todo el clip). Lo que llevó
cada clip queda en `clips/<id>.json` (`herramientas`, `marca`), para comparar resultados después.

## 2. Qué se encontró al leer el código

| # | Hallazgo | Consecuencia en el diseño |
|---|---|---|
| 1 | **Editar un clip en Revisión lo recorta con valores por defecto** (`edit_clip` llama a `_cut_clip` sin estilo de título, mood, layout, persona ni CTA). Ya pasa hoy; `revisar_clips.py` tiene el mismo problema. | Se corrige primero: si no, cada edición borraría la marca. |
| 2 | `estilo_texto` **ya tiene** los tres casos de CLIP-139: `fijo` (todo el clip), `fijo_inicial` (apertura) y `sin_texto`. | No se inventa un campo nuevo. |
| 3 | `_sanitize_text` **borra los emojis**, porque `drawtext` no los dibuja a color. | El título se dibuja como imagen (Pillow) y se superpone. |
| 4 | Facebook acepta Reels de hasta **90 s**. De 480 clips en disco, 36 pasan de 87,5 s. | La placa se omite si el clip quedaría en más de 90 s. |
| 5 | Un corte puede durar **menos** de lo pedido (fin del video). En la prueba, la placa no se activó por eso. | La placa se calcula con la duración real disponible. |
| 6 | 119 de 189 clips de Yolu llevan un CTA escrito en los últimos 3 s. | Con placa no hay CTA: serían dos llamados seguidos. |
| 7 | El título de Fritz está fijado en `contorno` hasta **re-medir el 2026-12-31** (CLIP-119). | Fritz empieza después, para no mezclar dos cambios en la medición. |
| 9 | **Los clips de directos no se podían editar**: el video vive en la carpeta del directo, no en la de la sesión. | Se usa el video con que se lanzó la sesión (`video_de_sesion`). |
| 10 | Los directos (1:2) ocupan 960 px de los 1080 de ancho. | El título se limita a 900 px. |
| 8 | La pantalla partida se aprobó con clips **verticales**; para horizontales es una conclusión, no algo visto. | Necesita su contraste antes de activarse. |

## 3. Decisiones

### D1 · La marca vive en un archivo, por cuenta
`legacy/config/marcas.yaml`. El nicho apunta a una marca, y varios nichos pueden apuntar a la misma:

```yaml
marcas:
  vacilon: {nombre: NANDOCLIPS, sello: NANDO, distintivo: VACILÓN, color: "#FF2D2D"}
  chamba:  {nombre: NANDOCLIPS, sello: NANDO, distintivo: CHAMBA,  color: "#FFD600"}
nichos:
  tio_yolu: {marca: vacilon, activa: true}
  zapatillas_peru: {marca: chamba, activa: false}   # después del 2026-12-31
```

`activa: false` vuelve al corte actual en la siguiente corrida, sin tocar código: es la marcha atrás.

### D2 · Un módulo nuevo, separado del cortador
`legacy/edicion_video/marca.py`: lee la configuración, dibuja las imágenes (título, título de apertura, marca de agua,
placa) y arma el tramo de FFmpeg. El cortador, que ya tiene 1.426 líneas, solo lo llama. Si algo falla al dibujar, el clip
sale con el título actual y se avisa: **nunca se pierde un clip por la marca**.

### D3 · Todo en una sola pasada de FFmpeg
Alternativa: una segunda pasada sobre el clip terminado, más simple, pero recomprime la imagen y duplica el trabajo.
**Probado** con 10 s de un clip vertical: 5,3 s de corte normal frente a 6,7 s con título, marca de agua y placa (25 % más;
una sola medición). El clip salió de 12,5 s con audio y video parejos, y sin avisos del control de calidad.

### D4 · Emojis iguales en cualquier máquina
**Noto Color Emoji** (licencia libre OFL) dentro del repo, en lugar del de Windows, que además no tiene 🥹. Los emojis
compuestos (banderas, familias) necesitan un componente que aquí no está instalado: si aparece uno, se omite. Pillow pasa a
`requirements.txt`, porque hoy está instalado pero no declarado. Descargar la fuente requiere el OK del operador.

### D5 · Título: tres opciones, "todo el clip" por defecto
El valor por defecto no cambia. La apertura dura según el largo del texto (de 3 a 7 s, la función ya existe). En clips de
varios tramos, "todo el clip" se mantiene en todos los tramos; hoy el título solo sale en el primero.

### D6 · Placa final en la mitad de los clips (apagada hasta el OK)
Interruptor `EDICION_PLACA_FINAL`: `no` (valor por defecto) | `mitad` | `todos`.

Reparto estable por clip, como en CLIP-44, y la variante queda en `clips/<id>.json`. Así se mide si la placa ayuda o si la
gente se va antes del final. Alternativa: ponerla en todos, con más presencia de marca, pero sin saber si resta vistas.

### D7 · Marca de agua
El **sello** de la cuenta (NANDO + distintivo, inclinado como un sticker; lo dibuja `marca.sello`) en la **esquina inferior
derecha**. El operador descartó el texto centrado y eligió este logo y esta posición entre cinco propuestas (2026-12-19),
sabiendo que en TikTok el disco de la música puede tapar parte del borde. Con sello, el llamado final (CTA) sube de y=1780
a y=1580 para no quedar debajo. La placa final usa el mismo sello.

### D8 · Pantalla partida, en un segundo paso
- Se aplica solo si la fuente es horizontal y hay dos caras en al menos el 30 % del clip; si no, encuadre actual.
- Reutiliza `_build_vf_splitscreen`, con la proporción como parámetro (50/50) en lugar de la constante global.
- **Campo de uso:** 223 de 237 clips de Fritz con fuente en disco son horizontales; en una muestra de 16, 9 cumplen. En
  Yolu casi no aplica, porque sus directos son verticales.
- Primero, contraste de 10 clips horizontales de Fritz. Con el OK, se integra.

### D9 · Foto abajo que suma contexto (CLIP-144)
El video arriba y, abajo, una foto del producto que se nombra. Contraste de 10 clips de Fritz el 2026-12-22
(`stream_data/_v3_imagen_abajo`). El operador se queda con los dos modos, usados con criterio:

| El clip | Foto |
|---|---|
| Un solo producto de principio a fin y corto (hasta unos 25 s) | Todo el clip |
| Más largo, o el producto es solo una parte | Solo al nombrarlo |
| Varios productos | Una foto por producto, cada una en su momento |
| El producto ya se ve grande, no hay nada que mostrar o no hay una foto segura | Sin foto |

Los 25 s son un punto de partida, no un dato medido.

**Paso 1 (este): la elige el operador** en Revisión → Editar → *Foto abajo*.
- La foto es un cuadro del **mismo video**, recortado. No hay subida de archivos ni imágenes de internet.
- Se guarda en la entrada del clip (`imagenes`: segundo del video, recorte en fracciones, desde y hasta). No se guarda la
  imagen: se vuelve a sacar del video en cada corte. Los tiempos son **del video**, no del clip: si se mueve el inicio,
  la foto sigue entrando con la frase.
- `edicion_video/imagen_abajo.py` envuelve el filtro que ya había (encuadre o pantalla partida) y encima, mientras hay
  foto, pone los dos paneles con la geometría de CLIP-138. El título baja a la unión, con marca y sin ella.
- **Si algo falla, el clip sale normal** y la tarjeta avisa "salió sin la foto". Sin foto elegida, el corte es el de antes.
- Solo fuente horizontal, que es lo validado. Interruptor: `EDICION_IMAGEN_ABAJO`, prendido por defecto.
- `clips/<id>.json` anota el modo (`imagen_abajo`) para cruzarlo con la audiencia.

**Paso 2 (OK aparte): el sistema propone y el operador aprueba.** Las fotos elegidas en el paso 1 son la referencia para
medir si acierta. Riesgo principal: una foto de otro producto junto a un precio.

### D10 · Difuminar el logo de otra app (CLIP-145)
TikTok no recomienda videos con la marca de agua o el logo de otro; 10 de los 11 clips restringidos de Fritz llevaban el
de PRISM Live (CLIP-126). El operador comparó cuatro formas de quitarlo en 5 clips (recortar, tapar con franja, rellenar
y difuminar) y eligió **difuminar** el 2026-12-22. Un difuminado simple dejaba leer "PRISM": se rellena la caja del logo
con lo que la rodea, se difumina y el borde se desvanece.

- `edicion_video/logo_ajeno.py` busca el logo **una vez por video** en la mediana de cuadros repartidos: lo que se mueve se
  borra y el logo, que está quieto, queda. Lo guarda en `logo_ajeno.json` de la sesión.
- Antes de cada corte comprueba si se ve **en ese clip**: hay directos que lo tienen solo en una parte.
- El filtro va primero, sobre la fuente, así que sirve igual con encuadre, pantalla partida, foto abajo o video completo.
- **Sin logo, el corte es el de antes. Con duda no toca nada** y avisa en la tarjeta. Si el difuminado falla, el clip sale
  sin él y avisa. Después de difuminar vuelve a mirar: si todavía se parece al logo, también avisa.
- Interruptor: `EDICION_LOGO_AJENO` (*Difuminar logos ajenos*), prendido por defecto.
- `clips/<id>.json` anota `logo_difuminado`, para comparar cuántos clips restringe TikTok.
- **Logos conocidos:** PRISM Live y los dos diseños de Kick (Fritz y Franco). Uno nuevo es un recorte en
  `assets/logos/` y una línea en `LOGOS`. Un logo que no esté ahí **no se detecta ni se avisa**.

## 4. Orden de trabajo

| Paso | Qué | Ticket | Se comprueba con |
|---|---|---|---|
| 1 | Un solo lugar arma los parámetros del corte; lo usan el pipeline y la edición en Revisión | CLIP-137 | Editar un clip conserva su estilo |
| 2 | `marcas.yaml`, `marca.py` y título de marca | CLIP-137 | Vacilón con marca; Franco y Fritz sin cambios |
| 3 | Apertura y selector de título en Revisión | CLIP-139 | Cambiar el título de un clip y verlo recortado |
| 4 | Placa, marca de agua y selector de placa | CLIP-142 | Clip de 89 s sin placa; clip sin CTA duplicado |
| 5 | **Demo:** 10 clips de Yolu, en carpeta aparte | — | El operador decide |
| 6 | Contraste horizontal de pantalla partida y, con OK, su integración | CLIP-138 | Integrada (OK 2026-12-21) |
| 7 | Foto abajo, paso 1: la elige el operador | CLIP-144 | Clips reales de Fritz con foto fija y por momentos |
| 8 | Difuminar el logo de otra app | CLIP-145 | Directos con y sin logo; clips nuevos sin restricción por logo |

Pasos 1 a 4 en un PR, con un commit por paso. El paso 6, en otro PR.

## 5. Pruebas

- **Automáticas:** configuración (nicho sin marca, marca inactiva, color inválido), título largo que no se sale del cuadro,
  emojis, reparto estable de la placa, límite de 90 s, video más corto que lo pedido, clip de varios tramos, fallo al dibujar
  → corte actual, y edición que conserva el estilo.
- **No regresión:** sin marca activa, el comando de FFmpeg debe ser idéntico al de hoy.
- **Control de calidad:** la placa no debe dispararlo como imagen congelada ni como silencio.

## 6. Riesgos

| Riesgo | Cómo se cubre |
|---|---|
| La placa baja el porcentaje visto | Mitad y mitad, y se compara al medir |
| Varios cambios a la vez en Yolu (título de fan, tipografía, marca de agua) | Solo la placa se podrá medir por separado; del resto se mira el conjunto, antes y después |
| Clips ya en cola | No se recortan: la marca sale solo en los nuevos. La cola de Yolu llega al 4–5/01, así que se verá publicada desde entonces, salvo que se adelanten clips |
| Cambio en el código que usa el pipeline | Se comprueba que no haya corridas activas; el operador reinicia `levantar` |

## 7. Lo que decidió el operador (2026-12-18)

1. **Marca de agua:** sí. **Placa:** no se usa hasta su OK.
2. **Un interruptor por herramienta.**
3. **OK para desarrollar** los pasos 1 a 5. Fritz espera al 2026-12-31 (recomendación, sin objeción).

**Falta:** el OK de la demo (`stream_data/_v3_demo_marca`) para integrar; después, el paso 6.
