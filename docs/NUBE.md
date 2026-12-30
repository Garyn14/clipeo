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
| 4 | Panel | Página en internet **con usuario y contraseña**. Hoy no tiene ninguna: no se expone antes de tenerla | Sí |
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
