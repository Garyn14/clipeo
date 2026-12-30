# Pasar Clipeo a la nube: definiciones

**Estado (2026-12-30): solo definición. Nada implementado ni contratado.** El operador y el equipo de TI lo revisan punto
por punto. Cada desarrollo, contratación o borrado necesita un OK aparte.

**Idea:** que Clipeo funcione sin la PC con el menor gasto posible. Una máquina pequeña con Linux (panel, base de datos e IA) y Lambdas para lo demás. Amplify (AWS) se
descartó por ahora: solo cubre el panel y la base de datos.

| # | Capa | Definición | Decidido |
|---|---|---|---|
| 1 | Grabar directos | **Solo en la nube**: se descarta grabar en la PC. Ya funciona en AWS; la PC se apaga cuando la nube esté probada | Sí |
| 2 | Publicar | Ya funciona en AWS | — |
| 3 | Transcribir | Groq, llamado desde la nube. La PC nunca transcribe | Sí |
| 4 | Panel | Página en internet **con usuario y contraseña**. Hoy no tiene ninguna: no se expone antes de tenerla. Frontend en S3 + CloudFront; backend en la máquina, que solo acepta lo que viene de CloudFront, con ese tramo cifrado | Sí |
| 5 | Base de datos | La misma (SQLite), con copia diaria cifrada que incluya los archivos de contexto, correcciones y métricas | Sí |
| 6 | Videos | Borrado automático, ver abajo | Sí |
| 7 | Editar los videos | 4 Lambdas con FFmpeg, ver abajo | Sí |
| 8 | IA | Claude Code con la cuenta del operador, igual que en la PC. Con el primer cliente que pague, API | Sí |

## 6. Cuánto se guarda cada cosa

| Qué | Cuánto |
|---|---|
| Video original | 7 días después de publicar el **último** clip de ese video, ya con la medición de los 7 días |
| Clips terminados | 90 días |
| Transcripciones, decisiones y vistas | Siempre |

- **No se borran solos:** directos sin revisar (aviso a las 2 semanas), originales con clips en cola o con error, y los de la
  evaluación de calidad.
- **Se pierde:** volver a cortar o alargar un clip de ese video.
- **Los originales que ya están en la PC** (114 GB en total) van aparte: lista y OK del operador antes de borrar.
- **Costo:** los videos no se respaldan en S3, para no salir de la capa gratuita de AWS.

## 7. Edición en 4 Lambdas

| Lambda | Qué hace | Corre |
|---|---|---|
| 1. Preparar | Datos del video y logos ajenos | Una por directo |
| 2. Analizar | Caras, encuadre o pantalla partida → plan de edición | Una por clip |
| 3. Armar | Corte, vertical, título, sello y difuminado, en **una sola pasada** de FFmpeg | Una por clip |
| 4. Revisar | Pantalla negra, imagen congelada, silencios | Una por clip |

- La 3 no se parte más: cada pasada recomprime el video (calidad y costo). Corregir un título repite solo la 3 y la 4.
- Hoy la 2 y la 3 están en la misma función (`_cut_clip`): hay que separarlas. El video original tiene que estar en S3.
- **Prueba antes de adoptarlo:** los mismos 10 clips en la PC y en Lambda: tiempo, costo y que letras y emojis salgan iguales.

## 8. IA

- Claude Code en la máquina pequeña, con el acceso de larga duración que genera el operador (`claude setup-token`; Clipeo ya
  lo admite). Es el mismo cupo de su plan: conviene procesar de madrugada.
- **Haiku 5.5 no sirve como juez** (2026-12-30, 43 casos de Yolu): acierto 0,43 en 3 corridas, contra 0,60 de Sonnet 5.5 en
  una corrida y 0,60 en la línea base del 27/12. Da casi la misma fuerza a buenos y malos (3,2), así que mover el umbral no lo arregla.
- **Si se pasa a la API:** con el consumo de diciembre, unos US$ 32–42 al mes con Sonnet 5.5; por lotes, la mitad.

## Al implementar
- Un solo Clipeo encendido a la vez: con la PC y el servidor activos se podría publicar dos veces el mismo clip.
- Convertir las rutas de Windows guardadas en la base, y registrar la nueva dirección en Google y Meta (OAuth).
- La descarga de YouTube falló desde la nube al probarla; puede que deba seguir en la PC.

## Plan: 100 % nube, un cliente por vez

Primero Tío Yolu; Fritz y Franco siguen en la PC hasta que Yolu esté estable. Se pasa a la etapa siguiente solo si se cumple
su condición. Cada etapa de código va con ticket y OK del operador.

| Etapa | Qué se hace | Se pasa si… |
|---|---|---|
| 0. Pruebas baratas | 10 clips en Lambda contra los de la PC; descargar 3 videos de YouTube desde la nube; aviso de gasto en AWS; confirmar `t4g.small` y disco gratis en la cuenta, precios, 2 GB de memoria con Claude Code, salida solo por IPv6 y Claude Code dentro de una Lambda | Se ven iguales y el costo medido cabe en la estimación |
| 1. Panel seguro | Usuario y contraseña; Clipeo empaquetado para Linux | Sin entrar no se ve ni se cambia nada; pruebas en verde |
| 2. Máquina | Se crea la EC2 con OK del operador, que genera el acceso de Claude; se instala el panel con copia diaria, encendido programado y a pedido | Funciona encendida y se recupera una copia |
| 3. Proceso completo | Directo grabado → transcribir → IA → editar → revisión, sin la PC | Un directo de Yolu llega a la revisión con la PC apagada |
| 4. Ensayo | 5 directos de Yolu en la nube **sin publicar**, contra lo que hace la PC | El operador aprueba los clips; ningún directo perdido |
| 5. Cambio de Yolu | Se pausa Yolu en la PC, se copian sus datos y publica la nube. Vuelta atrás: reactivar la PC | 2 semanas sin fallos ni clips repetidos |
| 6. Siguientes | Fritz, después Franco; se apaga lo de la PC | Igual que Yolu |

**YouTube decide si es 100 %:** en 30 días, 68 de los 313 clips de Yolu salieron de videos de YouTube. Si la descarga desde la
nube sigue bloqueada, esos videos se subirían a mano al panel. No se busca saltar el bloqueo.

## Costo mensual estimado, solo Yolu

Volumen medido del 2026-11-30 al 2026-12-30 (incluye algunas pruebas): 29 h de video, 20 GB, 313 clips, 617 consultas a la IA.

| Concepto | Esperado | Techo prudente | Cuenta |
|---|---|---|---|
| Máquina `t4g.small` (2 GB) | 0 | 0 | Gratis 750 h al mes hasta el 2027-12-31; compartidas con el otro proyecto |
| Disco de 20 GB | US$ 1,6 | US$ 1,6 | Se paga también apagada |
| Dirección IPv4 | US$ 0,5 | US$ 3,7 | US$ 0,005/h: 3 h al día o siempre encendida. No fija: se suelta al apagar |
| Lambda: grabar, vigilar y editar | 0 | US$ 4 | 170.000–245.000 GB-s; gratis hasta 400.000, compartidos con el otro proyecto |
| S3 | US$ 0,7 | US$ 1 | Unos 30 GB a US$ 0,023 |
| Groq | 0 | US$ 4,4 | 29 h con los dos modelos a US$ 0,151/h si se sale del plan gratis (2 h al día por modelo) |
| Panel por CloudFront | 0 | 0 | Dirección `*.cloudfront.net` gratis, sin dominio propio |
| IA | 0 | 0 | Cuenta de Claude del operador (el plan ya se paga) |
| **Total** | **≈ US$ 3** | **≈ US$ 15** | |

- Con la IA por API: unos US$ 13 más al mes por lotes, o 27 al precio normal.
- **Sin confirmar:** precios del disco y la dirección, cuánto gasta el otro proyecto de la capa gratuita y el tiempo real de la
  edición en Lambda (supuesto: 360–600 GB-s por clip). La etapa 0 mide lo último.
- Sumar a Fritz usa la misma máquina; crecen Lambda, S3 y Groq.
