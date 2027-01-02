# Pasar Clipeo a la nube: definiciones

**Estado (2026-12-30): etapas 1 y 2 construidas (CLIP-172, 173 y 174); de la 2 falta revisar el costo real tras una semana. Etapa 3 aprobada: la parte 3A está construida (CLIP-175).** El operador y el equipo de TI lo revisan punto
por punto. Cada desarrollo, contratación o borrado necesita un OK aparte.

**Idea:** que Clipeo funcione sin la PC con el menor gasto posible. Una máquina pequeña con Linux (panel, base de datos e IA) y Lambdas para lo demás. Amplify (AWS) se
descartó por ahora: solo cubre el panel y la base de datos.

| # | Capa | Definición | Decidido |
|---|---|---|---|
| 1 | Grabar directos | **Solo en la nube**: se descarta grabar en la PC. Ya funciona en AWS; la PC se apaga cuando la nube esté probada | Sí |
| 2 | Publicar | Ya funciona en AWS | — |
| 3 | Transcribir | Groq, llamado desde la nube. La PC nunca transcribe | Sí |
| 4 | Panel | Página en internet **con usuario y contraseña** (CLIP-172). Frontend en S3 + CloudFront; backend en la máquina, que solo acepta lo que viene de CloudFront, con ese tramo cifrado | Sí |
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

- **En la máquina de AWS el plazo es otro (CLIP-179):** 7 días no caben en 20 GB. Ver *Borrado de originales en la máquina*.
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

**La PC se retira (operador, 2026-12-31): 100 % nube, sin vuelta atrás a la PC.** Primero Tío Yolu; Fritz y Franco siguen en la PC solo hasta su pase. Se pasa a la etapa siguiente solo si se cumple
su condición. Cada etapa de código va con ticket y OK del operador.

| Etapa | Qué se hace | Se pasa si… |
|---|---|---|
| 0. Pruebas baratas | 10 clips en Lambda contra los de la PC; descargar 3 videos de YouTube desde la nube; aviso de gasto en AWS; confirmar `t4g.small` y disco gratis en la cuenta, precios, 2 GB de memoria con Claude Code, salida solo por IPv6 y Claude Code dentro de una Lambda | Se ven iguales y el costo medido cabe en la estimación |
| 1. Panel seguro | Usuario y contraseña (CLIP-172); Clipeo en Linux (CLIP-173, [`infra/servidor/`](../infra/servidor/README.md)) | Sin entrar no se ve ni se cambia nada; pruebas en verde |
| 2. Máquina | Se crea la EC2 con OK del operador, que genera el acceso de Claude; se instala el panel con copia diaria, encendido programado y a pedido | Funciona encendida y se recupera una copia |
| 3. Proceso completo | Directo grabado → transcribir → IA → editar → revisión, sin la PC | Un directo de Yolu llega a la revisión con la PC apagada |
| 4. Ensayo | 5 directos de Yolu en la nube **sin publicar** | El operador aprueba los clips; ningún directo perdido |
| 5. Cambio de Yolu | Se cierra Yolu en la PC, se copian sus datos y publica la nube. Pase de ida | 2 semanas sin fallos ni clips repetidos |
| 6. Siguientes | Fritz, después Franco; se retira la PC y su credencial | Igual que Yolu |

**YouTube decide si es 100 %:** en 30 días, 68 de los 313 clips de Yolu salieron de videos de YouTube. Si la descarga desde la
nube sigue bloqueada, esos videos se subirían a mano al panel. No se busca saltar el bloqueo.

## Costo mensual estimado, solo Yolu

Volumen medido del 2026-11-30 al 2026-12-30 (incluye algunas pruebas): 29 h de video, 20 GB, 313 clips, 617 consultas a la IA.

| Concepto | Esperado | Techo prudente | Cuenta |
|---|---|---|---|
| Máquina `t4g.small` (2 GB) | 0 | 0 | Gratis 750 h al mes hasta el 2027-12-31; compartidas con el otro proyecto |
| Disco de 20 GB | US$ 1,6 | US$ 1,6 | Se paga también apagada |
| Dirección IPv4 | US$ 0,5 | US$ 3,7 | US$ 0,005/h: 3 h al día o siempre encendida. No fija: se suelta al apagar |
| Lambda: grabar, vigilar y editar | 0 | US$ 2 | Unos 112.000 GB-s (editar, 51.000); gratis hasta 400.000, compartidos con el otro proyecto |
| S3 | US$ 0,7 | US$ 1 | Unos 30 GB a US$ 0,023 |
| Groq | 0 | US$ 4,4 | 29 h con los dos modelos a US$ 0,151/h si se sale del plan gratis (2 h al día por modelo) |
| Panel por CloudFront | 0 | 0 | Dirección `*.cloudfront.net` gratis, sin dominio propio |
| IA | 0 | 0 | Cuenta de Claude del operador (el plan ya se paga) |
| **Total** | **≈ US$ 3** | **≈ US$ 13** | |

- Con la IA por API: unos US$ 13 más al mes por lotes, o 27 al precio normal.
- **Confirmado el 2026-12-30** en la lista de precios de AWS (Ohio): disco US$ 0,08 por GB, IPv4 US$ 0,005/h y `t4g.small`
  US$ 0,0168/h si no fuera gratis (US$ 1,5 al mes con 3 h al día).
- **`t4g.small` gratis:** AWS la ofrece a cuentas nuevas y existentes, 750 h al mes hasta el 2027-12-31, sumando todas las `t4g.small`
  de la cuenta u organización. El otro proyecto usa `t4g.medium`, que no entra en la oferta: esas horas están libres. No cubre los créditos de CPU excedentes: la máquina va en modo estándar, que no los genera.
- **Créditos (2026-12-30):** a la cuenta le quedan US$ 130,78 y cubrieron todo el uso de diciembre (US$ 11,32, casi todo del otro
  proyecto; Clipeo, US$ 0,10). Mientras duren, lo de Clipeo también sale de ahí.
- **Sin confirmar:** que la `t4g.small` salga en 0 (se ve al crearla).
- Sumar a Fritz usa la misma máquina; crecen Lambda, S3 y Groq.

## Resultados de la etapa 0 (CLIP-170, 2026-12-30)

**Edición en Lambda: funciona.** Los mismos 10 clips de Yolu, con el código actual sin cambios (Lambda arm64, 3.008 MB, el máximo
que permite la cuenta):

| | PC | Lambda |
|---|---|---|
| Clips correctos | 10 de 10 | 10 de 10 |
| Tiempo de corte por clip | 20 s | 46 s (56 s con descargas) |
| Los 10 clips | 204 s, uno tras otro | 88 s, a la vez |
| Costo por clip | — | 164 GB-s: US$ 0,002–0,003 fuera de la capa gratuita |

- Misma duración, cuadros, títulos, tildes, emojis y sello en los 10; el volumen varía 0,4 dB o menos.
- **Error hallado en la PC:** con FFmpeg 9.0.2 (Windows) el acercamiento del momento de énfasis se va a la esquina superior izquierda en
  vez de al centro; con 9.1 (Lambda) queda centrado. Prueba: un punto central pasa de (360, 640) a (412, 736) en la PC y no se
  mueve en Lambda. Es la causa hallada en el clip revisado cuadro a cuadro; fuera de ese tramo el parecido es 0,99.
- Con 1.769 MB cuesta más (160 GB-s frente a 143 en el mismo clip) y tarda el doble. La búsqueda del logo ajeno: 39 GB-s por trozo de 30 min.

**YouTube: bloqueado.** 3 de 3 videos piden iniciar sesión para comprobar que no es un robot; los mismos 3 están disponibles desde
la PC. No se busca saltar el bloqueo: esos videos se suben a mano o se descargan desde la PC.

Repetido el 2026-12-31 desde la máquina, a pedido del operador, con el mismo comando que la PC (que tampoco inicia sesión): **1 de 20 intentos** pasó
(5 videos; dos versiones del programa, con y sin Deno, IPv4 y la conexión normal). En la PC pasaron 5 de 5 a la misma hora. El único acierto no se repitió.

- **La lista de videos nuevos sí funciona desde la nube** (2 de 2 canales): *Buscar videos nuevos* sirve; solo falla la descarga.
- **Kick sí responde desde la nube:** entregó el enlace de descarga de un directo grabado (falta una descarga completa). Kick los borra a los ~7 días.
- **Vía oficial de Google (Data Portability API):** entrega los videos del propio canal en formato original, pero no está disponible en Perú.
- **Iniciar sesión con una cuenta en la máquina:** descartado; se salta el control de YouTube y arriesga los canales.

**IPv6:** Claude y Groq publican direcciones IPv6; falta probarlo desde AWS.

**Claude Code: entra en 2 GB, y también corre dentro de una Lambda.** Misma versión que la PC (2.1.296), con respuestas simuladas y un
pedido de 160 KB (el mayor de Yolu es de 66 KB):

| Memoria de la función | Usa Claude Code | Demora propia por consulta |
|---|---|---|
| 2.048 MB | 251 MB | 0,6 s |
| 1.024 MB | 245 MB | 1 s |
| 512 MB | 249 MB | 2,5 s |

Desde AWS se llega a Anthropic y a Groq (responden que falta la llave). 
**Consulta real: funciona** con la cuenta del operador desde AWS (acceso de `claude setup-token`, cifrado en `/clipeo/apps/claude`,
dura un año). Un pedido real de Yolu tardó 9,6 s (12,4 s en la PC), con el mismo modelo y el mismo título. Con esto la
opción sin máquina (todo en Lambda) es posible para la IA; sigue faltando rehacer el panel y la base de datos.

**Pendiente:** `t4g.small` gratis en la cuenta y aviso de gasto (permisos del
operador) y salida por IPv6 desde AWS.

## Etapa 2: diseño y permisos (CLIP-174, en curso)

- **La máquina no se expone:** sin puertos abiertos a internet; solo recibe a CloudFront por la red interna de AWS (*VPC origin*, sin
  cargo propio en la página de precios; necesita la distribución de pago por uso, cuya capa gratis es de 1 TB y 10 millones de peticiones
  al mes, no el plan gratis de tarifa plana). Se administra con Session Manager: sin SSH ni llaves.
- **Por probar:** si una máquina con IPv4 propia para salir sirve como VPC origin, o si debe salir solo por IPv6; y que tras
  apagarla y encenderla CloudFront la siga encontrando. AWS no lo aclara en esa página.
- **Encendido a pedido:** con la máquina apagada la pantalla abre pero no hay datos; hace falta un botón *Encender* que pida la
  misma contraseña.

**Permisos para el rol `clipeo-deployer`** (aplicados el 2026-12-30 los de la máquina y el aviso; los de CloudFront, cuando toque la
página):

| Para | Alcance |
|---|---|
| Máquina, disco y red | Solo `us-east-2`; crear exige la etiqueta `proyecto=clipeo` y tipo `t4g.small`; cambiar o borrar, solo lo que tenga esa etiqueta |
| CloudFront | Crear y administrar la distribución de Clipeo |
| Aviso de gasto | **Creado:** avisa a los US$ 1,5 y 3 de gasto variable de Clipeo. El disco y la dirección (unos US$ 2 fijos) no se pueden separar del otro proyecto |
| Rol de la máquina | Con el mismo límite que los demás (`clipeo-boundary`), más lo mínimo de Session Manager |

El otro proyecto de la cuenta queda fuera en todos los casos.

**Máquina creada y probada (2026-12-30).** Apagada salvo cuando se usa.

| Prueba | Resultado |
|---|---|
| Instalación completa, sin intervenir | unos 3 min |
| Entrar desde internet (puertos 22, 80, 443 y 8000) | cerrados |
| Claude con la cuenta del operador | responde en 2,7 s |
| Groq y Anthropic por IPv4 y por IPv6 | se llega por las dos; con la llave del operador, Groq transcribe un audio de prueba en 0,3 s |
| Memoria, con Claude y un corte a la vez | quedó 1 GB libre en el primer minuto, de 1,8 GB |
| Apagar y encender | panel listo en 28 s, datos intactos; apagada no conserva la dirección IPv4 |
| Cortar un clip en la máquina | sale bien, pero **157 s** contra 13 s en la PC |

- **Por qué es lenta cortando:** en modo estándar AWS le retiene procesador cuando gasta sus créditos (36 % retenido desde el
  arranque). Es el precio de que nunca cobre CPU extra. **Confirma que la edición va en Lambda** y no en la máquina.
- **IPv6 funciona:** se podría quitar la IPv4 (US$ 0,5 al mes) si todo lo demás también sale por ahí. GitHub no estaba en la prueba.

**Página creada (2026-12-30):** `https://d3oxkl6k7znq5j.cloudfront.net`, con `infra/aws/pagina.py`.

- La pantalla sale de un cubo privado y `/api/*` va a la máquina por la red interna de AWS. **La máquina no acepta a nadie más.**
- Desde internet y sin entrar, las 89 rutas protegidas del panel responden 401. El cubo y la máquina no responden directo.
- El usuario y la contraseña de la nube son aparte de los de la PC: los elige el operador con `maquina.py elegir-clave`. Su huella queda cifrada en AWS (`/clipeo/apps/acceso`) para el botón de encender.
- **Botón de encender** (`infra/aws/encender.py`): con la máquina apagada, la entrada pide usuario y contraseña, la enciende, espera y
  entra sola. Lo atiende una función aparte que solo puede encender esa máquina, con 5 intentos por minuto entre todos. Si alguien la
  bloquea a propósito, queda `maquina.py encender`.
- **Copia de respaldo** (`infra/servidor/respaldo.py`): cada hora mientras la máquina está encendida y una última al apagar; sin cambios
  no sube nada (comprobado también en un apagado real). Queda una por día durante 30 días. Lleva la base, sesiones y transcripciones, contexto, correcciones, clientes y métricas;
  no lleva videos ni llaves de Claude y Groq. La base sí incluye los permisos de las cuentas conectadas: por eso el cubo es privado y
  cifrado, y la máquina no puede borrar copias. Con los datos de todos los clientes pesa 15,3 MB: alrededor de US$ 0,01 al mes.
  Recuperar: `maquina.py restaurar [FECHA]`. Si una copia falla, llega un correo.
- **Para borrar todo**, primero va la página y después la máquina: la conexión privada cuelga de su red. Hoy no hay permisos para borrarla; se agregan ese día.

## Etapa 3: diseño (aprobado el 2026-12-30)

**Meta:** un directo de Yolu llega a la revisión con la PC apagada. Publicar sigue apagado en la nube; la PC trabaja igual que hoy.

```
Directo grabado (S3) → máquina: une, saca el audio → Groq → Claude → pide los cortes → Lambda: un clip por función, a la vez
                                                                                        ↓
                            revisión en la página  ←  máquina: guarda los clips y se apaga sola
```

**Cuánto tarda.** Medido en 49 trozos de directos de Yolu procesados en la PC (mediana: 28 min de video y 4 clips):

| Paso | Dónde | Hoy en la PC | En la nube (estimado) |
|---|---|---|---|
| Transcribir | Groq | 168 s (casi todos con Colab) | parecido o menos |
| IA (picos, rangos, juez, textos) | Máquina → Claude | 146 s | igual |
| Cortar los clips | Lambda | 143 s, uno tras otro | alrededor de 60 s, a la vez |
| **Total por trozo** | | **unos 8 min** | **unos 6 min** |

Las 29 h de video al mes son unos 62 trozos: alrededor de 6 h de máquina al mes, muy por debajo de las 750 gratis.

### Partes, en orden

| Parte | Qué se hace | Está lista si… |
|---|---|---|
| **3A. Cortar en Lambda** | `cortar_item` es el único lugar que corta (pipeline y edición en la revisión): con un ajuste, manda el trabajo a la función `clipeo-editar`, que corre **el mismo código**. Si falla dos veces, corta la máquina: más lento, pero no se pierde el clip | Los 10 clips de la etapa 0 salen iguales, y corregir un título desde la página funciona |
| **3B. Traer los directos** | La máquina usa su propio rol en vez de la llave de la PC. Mientras dure el ensayo recibe una **copia**: hoy, cuando la PC baja un directo, lo borra de AWS, y las dos se lo quitarían | El mismo directo llega entero a la PC y a la máquina |
| **3C. Trabajar sola** | Se enciende de madrugada, procesa lo pendiente y se apaga al terminar. No se apaga con algo en proceso ni con alguien usando el panel. El apagado de seguridad pasa de las 4 a las 8 a. m. | Una noche completa sin intervenir, y sin quedarse encendida |
| **3D. Prueba completa** | Un directo de Yolu de punta a punta, con la PC sin participar | El operador ve los clips en la página; tiempo y costo medidos |

### Resultado de la parte 3A (CLIP-175, 2026-12-30)

| Prueba | Resultado |
|---|---|
| Los 10 clips de la etapa 0, PC contra Lambda | 10 de 10: misma duración, cuadros y títulos; idénticos a los de la etapa 0 |
| Un trozo de 9 clips pedido desde la máquina | 9 de 9 en **67 s** (en la propia máquina, entre 50 y 157 s *cada uno*) |
| Corregir un título desde la máquina | 43 s |
| Lambda no responde | Tras dos intentos, la máquina corta el clip: 50 s |
| Costo por clip | 114–131 GB-s: US$ 0,002 sin capa gratuita. Los 313 clips del mes usan el 10 % de lo gratis |

- Se enciende con `CORTE_MOTOR=lambda`, solo en la máquina de AWS. En la PC no cambia nada.
- El código viaja con cada trabajo, así que Lambda corta siempre con la misma versión que la máquina. La función se despliega una vez
  (`infra/aws/editar.py`) y no tiene permisos: recibe direcciones firmadas de un cubo privado que se vacía al día siguiente.
- **Queda para Fritz y Franco (etapa 6):** sus caras de referencia no están en la máquina; sin ellas el encuadre no sigue a la persona.

### Parte 3B: traer los directos (CLIP-176, 2026-12-31)

En vez de copiar archivos, **AWS conserva 7 días los directos de los clientes que ya procesa la máquina**, aunque la PC los haya bajado:

- La PC baja igual que siempre. Al avisar que ya lo tiene, AWS lo marca y deja de ofrecérselo; antes lo borraba.
- La máquina lee directo del cubo con su propio rol: solo los directos de Yolu, sin poder borrar, publicar ni ver otros clientes. No vigila
  TikTok ni manda el latido de "PC encendida", que haría creer a AWS que la PC está prendida y dejaría de grabar.
- La lista de clientes está en tres sitios (`maquina.py`, `instalar.sh`, `template.yaml`) y una prueba comprueba que coincidan.
- Costo: hasta 7 días de directos guardados, unos US$ 0,11 al mes.

Probado en la máquina con un directo armado para la prueba (55 MB en 4 pedazos): entero, un trozo, 2 s, y no lo repite.

**Hallazgo:** desde CLIP-173 el paquete de las Lambdas no incluía un archivo que usa YouTube. Lo publicado es anterior y funciona, pero el
siguiente despliegue habría detenido las publicaciones desde AWS. Corregido, con una prueba que importa el paquete aislado.

### Parte 3C: trabajar sola (CLIP-177, 2026-12-31)

Actualizado con CLIP-178 (reglas del operador, 2026-12-31):

- **1:30 a. m.:** un horario de AWS la enciende. Trae los directos ya terminados, del más antiguo al más nuevo, y procesa **4 por cliente**, de a
  un trozo (tiene 2 GB de memoria). Los de menos de 10 min también se procesan, pero no gastan uno de los 4. Lo demás queda para la noche siguiente.
- **Se apaga al terminar**, sin esperar una hora fija: 3 min después del último trabajo, si no queda nada por traer. Si hubo un error al traer,
  espera los 20 min normales, que dan tiempo a reintentar.
- **De día** se apaga tras **20 min** sin nada en proceso y sin nadie usando el panel. Una pestaña que nadie toca en 15 min no cuenta. De
  madrugada también espera a quien esté usando la página.
- **Botón *Apagar la máquina*** al pie de la barra lateral: pide confirmar y avisa si hay algo en proceso. Solo aparece en la nube.
- Siempre hace la copia de respaldo antes de apagarse.
- **Si algo falla** o se corta, se retoma una vez desde ese paso. Si vuelve a fallar, llega un correo.
- **4:00 a. m.:** apagado de seguridad, por si no se apagó sola. Lo que quede a medias se retoma la noche siguiente.
- De día no procesa nada por su cuenta: solo lo que se pida con *Procesar*.
- Código: `legacy/backend/app/directos/turno.py`. El panel no puede apagar la máquina: deja un archivo y systemd la apaga.
- Ajustes, en `/etc/clipeo.env`: `TURNO_HORAS` (01:30-04:00), `TURNO_DIRECTOS` (4), `TURNO_CORTO_MIN` (10), `TURNO_REPOSO_MIN` (20).
- **Para detenerlo:** desactivar el horario `clipeo/clipeo-maquina-encender`.

Probado en la máquina con 5,5 min de un directo de Yolu, sin tocarla (CLIP-177, antes de CLIP-178):

| Prueba | Resultado |
|---|---|
| Traer, procesar y cortar | 2 clips. 2 min 32 s de trabajo: transcribir 20 s, IA 72 s, cortar 60 s |
| Apagarse sola (con 3 min de reposo, para la prueba) | Sí, con la copia de respaldo hecha |
| Que el horario de AWS la encienda | Sí, adelantándolo unos minutos; después volvió a las 3:00 |

**Falta:** la primera noche real, con un directo grabado por la nube.

- **Antes de la etapa 5, que ningún clip salga dos veces (anotado con el operador el 2026-12-31, sin desarrollar):** lo aprobado en la página entra a la
  cola de la nube, separada de la de la PC. Al juntarlas, comparar por directo y minuto y dejar uno solo de cada clip; y que ningún directo se
  procese en los dos sitios a la vez. Hoy no hay riesgo: la nube no publica ni tiene cuentas conectadas. Ya hay un clip aprobado esperando
  ahí: `directo_tio_yolu_tioyolula1_20261230_140336_c001` («Arrugahuasi»).
- **Para vigilar cuando entren más clientes:** con 4 directos cada uno, tres clientes son hasta 12 por noche y la ventana es de 2 h 30 min. Medido
  el 2026-12-31: 1 h de directo son 18 clips en 14 min, más lo que tarde en prepararlo; algunos videos hay que convertirlos y eso llena
  el procesador. Yolu tuvo 17 directos y 10,5 h del 27 al 30 de diciembre, no las 29 h al mes que se habían estimado.

### Borrado de originales en la máquina (CLIP-179)

Un directo de 2 h ya preparado ocupa hasta 2,5 GB y Yolu ronda los 3 GB al día. `legacy/backend/app/directos/limpieza.py`:

- Borra solo el **video original** de cada trozo, **2 días después de terminar su revisión**. Si falta sitio para traer un directo, adelanta los ya
  revisados, del más antiguo al más nuevo, y solo si con eso alcanza.
- **Nunca:** lo que no se procesó, falló, espera revisión o está en proceso. En la PC no hace nada.
- Se conservan clips, transcripciones, decisiones y miniatura. **Se pierde** volver a cortar un clip de ese video, también para corregir su título.
- Cada borrado queda en `stream_data/_limpieza.jsonl`.
- **Nace apagado.** Ver qué borraría: `python -m app.directos.limpieza` desde `legacy/backend`. Encenderlo, con OK del operador: `LIMPIEZA_VIDEOS=1` en
  `/etc/clipeo.env`. Plazo: `LIMPIEZA_DIAS` (2).
- **Pendiente:** los clips terminados también ocupan (18 clips, 620 MB por hora de directo). Los 90 días previstos no caben en la máquina: definir su
  plazo antes de la etapa 5.

### Decisiones del operador (aceptadas las dos recomendaciones)

1. **Una función de edición en vez de 4 (recomendado para empezar).** Se había definido partirla en 4. La de una sola ya está probada con 10 de 10
   clips. Partirla obliga a separar por dentro el corte, que también usa la PC, con riesgo de cambiar los clips. Lo que se gana: corregir un título
   repetiría menos pasos. Hoy eso no ahorra dinero, porque cabe en lo gratis; si el volumen crece, se parte después.
2. **Procesar solo o a pedido.** Hoy un directo grabado en la nube espera a que el operador pulse *Procesar*. **Recomendado: automático de madrugada**, con
   tope de 2 h de video por noche (el límite gratis de Groq); el resto pasa a la noche siguiente. La alternativa, a pedido, gasta menos cupo de Claude en
   directos flojos, pero obliga a entrar y pulsar.

### Costo de la etapa 3, al mes

| Concepto | Esperado | Sin capa gratuita |
|---|---|---|
| Lambda: 313 clips a 164 GB-s | 0 | US$ 0,7 |
| S3: trozos de paso (se borran al día) y copias del ensayo (7 días) | US$ 0,15 | US$ 0,15 |
| Dirección IPv4 por las horas de madrugada | US$ 0,05–0,2 | igual |

No cambia el estimado de unos US$ 3 al mes para Yolu.

### Riesgos

- **Disco:** quedan 13 GB libres y Yolu graba unos 20 GB al mes. Unir un directo pide 5 veces su tamaño libre. Alcanza para el ensayo; **antes de la etapa 5** hay
  que encender el borrado automático (CLIP-179) y definir el de los clips terminados.
- **Código distinto en la máquina y en Lambda:** resuelto en 3A, el código viaja con cada trabajo.
- **Archivos que no están en git:** caras de referencia y el modelo que las reconoce. Se copian a mano una vez a un lugar privado.
- **Cupo de Claude:** es el mismo plan que usa el operador; procesar en la PC y en la nube el mismo directo gasta el doble durante el ensayo.
- **YouTube no entra en esta etapa:** la descarga está bloqueada desde la nube. Hará falta subir el video desde la página antes de la etapa 5
  (68 de los 313 clips de Yolu salieron de ahí).

## Etapa 5: la cola de publicación en la nube (CLIP-180, diseño aprobado el 2026-12-31)

**Decisión del operador (2026-12-31): 100 % nube. La PC queda en desuso y sin acceso.** El pase es de ida: no hay vuelta a la PC ni dos lados
trabajando a la vez. Reemplaza lo que digan en contra las secciones anteriores.

### Lo que ya está en AWS

Medido en la base real (solo lectura) el 2026-12-31:

- Las **conexiones** de TikTok, YouTube y Facebook de los tres clientes ya viven en AWS y desde ahí se renuevan (CLIP-110). No hay que moverlas.
- La cola de Yolu ya está **programada en AWS**: 192 clips, 566 publicaciones, hasta el 17 de febrero de 2027. Salen aunque la PC esté apagada.
- Lo que sigue en la PC es **quien manda**: la base que decide orden y horas, encarga lo nuevo, cancela y recoge resultados.

### 1. El pase de cada cliente, una sola vez

Un comando con `--ensayo`, que hace todo sobre copias y solo informa.

1. Comprobar que no haya nada procesándose ni enviándose, y guardar una copia de las dos bases en AWS.
2. **Cerrar al cliente en la PC:** `clipeo-api` deja de aceptarle encargos, cancelaciones, el retiro de la cuenta y el aviso de "PC encendida" para ese cliente.
   Se comprueba en AWS, así que una PC encendida después no puede tocar nada. Lo programado sigue saliendo.
3. Copiar a la máquina las filas de la cola (sin tokens), el historial (0,7 MB) y los textos de las 40 sesiones con clips pendientes (25 MB).
4. Quitar repetidos entre lo aprobado en la PC y en la nube (punto 2).
5. Comparar con AWS: mismos encargos y mismas horas. Lo programado conserva su identificador; no se cancela ni se vuelve a subir.
6. Encender en la máquina la publicación y las tendencias.

**Si algo falla** se corrige en la nube: se restaura la copia del paso 1 y se repite. Mientras tanto las publicaciones programadas siguen saliendo.

**Los 192 videos (4 GB) no se copian:** la máquina tiene 8,4 GB libres y AWS ya guarda el de cada publicación. Reprogramar no debe pedir el archivo local (hoy
se lee su duración: hay que guardarla). Esos 192 se podrán reordenar y quitar, pero no volver a cortar ni corregir el título del video.

**Permiso nuevo:** la máquina necesita invocar `clipeo-api`. Lo hará por un alias propio (`clipeo-api:nube`), para que la función distinga quién llama sin fiarse
del mensaje. Se pide al operador antes.

### 2. Repetidos, solo al juntar las colas

Con un único lado procesando, el riesgo está en el pase; no hace falta un control permanente. Regla: mismo cliente y misma **hora real** (inicio del trozo +
minuto del clip), y se pisan más de la mitad del clip más corto. En YouTube, mismo enlace y minuto. Probada con los 301 clips de Yolu en cola o publicados:
ubicó los 301 y señaló un solo par, de la misma sesión.

La PC y la nube llaman igual a la sesión de un mismo directo, y `clip_c001_01` puede ser otro momento en cada lado: si existe en los dos, la de la nube entra
con otro nombre.

### 3. Lo que todavía supone una PC

| Hoy | Queda así |
|---|---|
| **Reconectar una cuenta:** la autorización vuelve a `localhost` en YouTube y Facebook | Vuelve a la página de la nube. El operador registra esa dirección en las apps de Google y Meta; TikTok sigue igual (se pega la dirección de vuelta) |
| **Videos de YouTube:** los descarga la PC (68 de 313 clips de Yolu) | Botón para subir el video desde el navegador |
| **Tendencias:** motor de la PC | Se revisan en el encendido de la 1:30, al acabar los videos |
| **Medición:** motor de la PC | Fuera de CLIP-180 (operador, 2026-12-31): la hace el community manager (CLIPEO CM) |
| **Grabación:** AWS cede el turno si la PC está encendida | Graba siempre AWS |
| **Lo aprobado** se encarga mientras el panel está abierto | *Apagar* y el apagado solo esperan a que todo quede encargado |
| **Clips terminados:** se guardan en la PC | Plazo por definir: 620 MB por hora de directo no caben mucho tiempo en 20 GB |

### 4. Retirar la PC

- **Cliente por cliente:** Yolu, Fritz, Franco. Hasta su pase, Fritz y Franco dependen de la PC; faltan además sus caras de referencia en la máquina.
- **Con los tres en la nube:** se desactiva la credencial `clipeo-pc` y `levantar` deja de usarse.
- **Los datos de la PC (125 GB)** no se borran solos: se decide aparte qué se archiva y qué se elimina.
- **Desarrollo:** sigue haciéndose desde una computadora con el repositorio. No participa en la operación.

### 5. Orden

| Parte | Qué | Toca la cola real |
|---|---|---|
| 5A | Comando del pase con ensayo, repetidos y cierre de la PC por cliente | No: sobre copias |
| 5B | Reconectar cuentas, tendencias y apagado en la nube | No |
| 5C | Subir videos de YouTube desde la página | No |
| 5D | El pase real de Yolu | **Sí**, con OK aparte del operador |

El ensayo de 5 directos (etapa 4) corre en paralelo a 5A–5C y tiene que estar aprobado antes de 5D.

**Pruebas:** una PC desactualizada que intenta encargar, cancelar o retirar la cuenta; pase cortado en cada paso y repetido; ensayo con copia de la base real
comprobando 566 de 566.

**Costo:** no agrega recursos de pago; unas pocas llamadas más a una función que ya existe.

### Resultado de la parte 5A (2026-12-31)

`legacy/backend/app/pase.py`: `revisar`, `enviar`, `recibir` y `comparar`, con `--ensayo`. Uso en la cabecera del archivo.

- **Ensayo con copia de la cola real de Yolu:** 906 publicaciones y 6.471 eventos idénticos; 566 de 566 encargos iguales en AWS; la máquina calcula las mismas
  horas; ninguna llave en el paquete (7,9 MB, 40 s en recibirlo).
- **Qué impide empezar:** publicaciones sin programar en AWS, algo procesándose o una cuenta que no publique desde AWS.
- **Qué se queda en la PC** (`revisar` lo lista): sesiones sin terminar de revisar y directos sin procesar. Hoy, 2 y 14. Hay que resolverlos antes del pase.
- **Caducidad de los videos, corregida:** el cubo borraba todo a los 30 días y la cola llega a 50. 257 publicaciones de Yolu, desde el 25 de enero, habrían
  salido sin video; la PC las habría vuelto a subir, la nube no puede. Los clips pasan a 120 días. **Hay que desplegarlo antes del 24 de enero.**
- **Pendiente, con OK del operador:** desplegar en AWS y dar a la máquina permiso para el alias `clipeo-api:nube`.
- **Para 5B:** con el cliente cerrado, la PC ya no avisa que trajo un directo; AWS lo guarda 30 días en vez de 7. La máquina debe dar ese aviso.

### Resultado de la parte 5B (2026-12-31)

Solo código: nada instalado en la máquina ni desplegado en AWS. No cambia nada hasta encender los motores (5D).

- **Reconectar:** YouTube y Facebook vuelven a `<página>/api/publicaciones/cuentas/<plataforma>/callback`. Las llaves de las apps llegan de AWS a la memoria de la
  máquina (`secretos.py`); si falta el permiso, las de Claude y Groq cargan igual. El pase copia antes los datos de Facebook, que no estaban en AWS. El permiso
  nuevo de la cuenta se manda a AWS enseguida.
- **Tendencias:** de madrugada, después de los videos (2 GB de memoria no dan para las dos cosas), con 3 intentos como máximo por cliente.
- **Apagado:** espera a que AWS tenga todo lo aprobado, reordenado o quitado. Si AWS no responde, a los 20 minutos deja de esperar y avisa por correo; se programa
  al volver a encenderla. Una cuenta por reconectar no la retiene. El botón *Apagar* lo advierte.
- **Directos:** la máquina avisa que ya trajo cada uno (AWS lo borra a los 7 días) y manda las cuentas que hay que vigilar.
- **Contraste con una copia de la cola real:** 0 publicaciones pendientes en las cuentas de los tres clientes; no se quedaría encendida sin motivo.
- **Medición, fuera de Clipeo** (operador, 2026-12-31): vistas, likes y demás los lleva el CM con su propio registro; Clipeo solo produce y publica. No se
  construye lectura en la nube ni importador. Lo que el CM aprenda llega como pedido en Jira. La PC mide hasta el pase de cada cliente; después
  `metricas_publicados.jsonl` deja de crecer y la página Negocio muestra datos viejos: decidir si se retira del panel. Elegir, editar y publicar clips no lo usa.

**Ajustes de `/etc/clipeo.env` en 5D:** `PUBLICACION_REMOTO=aws`, `PUBLICACION_AWS_ALIAS=nube`, `PUBLICACION_MOTOR=1` y `REVISION_COLA_MOTOR=1`.
`DIRECTOS_MOTOR` y `MEDICION_MOTOR` siguen en 0.

**Pendiente del operador:** permiso para desplegar y para que la máquina lea las llaves de las apps y llame a `clipeo-api:nube`; registrar las dos direcciones de
vuelta en Google y Meta antes de 5D.

### Resultado de la parte 5C (2026-12-31)

Solo código: nada instalado en la máquina. Decisión del operador: mientras YouTube bloquee la nube, sus videos se suben a mano; Kick no hace falta subirlo.

- **En Fuentes:** *Buscar videos nuevos* sigue igual. En la nube, cada video de YouTube trae **Subir archivo**, y hay **Subir otro video** para los que no están
  en la lista (enlace opcional). Al terminar de subir se procesa solo.
- **Subida por la misma página** (`services/subidas.py`), en partes de 4 MB hacia el disco de la máquina. Se descartó pasar por S3: pedía permisos nuevos y
  una copia más. Si se corta internet, reintenta; si se cierra la página, el mismo archivo sigue donde quedó (3 días). Mientras algo sube, la máquina no se apaga
  por falta de uso; la emergencia de las 4:00 sí la apaga.
- **Comprobaciones:** que sea un video con audio, que quepa en el disco dejando 1 GB libre, que no esté ya procesado, y si dura distinto al de la lista, pregunta.
- **El proceso no cambia:** el archivo queda en su sesión como `stream_completo.mp4` con su ficha, y el pipeline da la descarga por hecha.
- **De a uno:** en la máquina, un video de Fuentes espera a que no haya nada en proceso, y los directos lo esperan a él (2 GB de memoria).
- **Limpieza (CLIP-179):** incluye estos originales 2 días después de revisados. Sigue apagada hasta que el operador apruebe la lista.
- **Costo estimado:** unos US$0,02 por GB que pasa por CloudFront hacia la máquina; un video de 2 GB, 4 centavos.

**Falta probar en la máquina:** una subida real por CloudFront, el turno de a uno y un video completo hasta sus clips. **Para después del pase de Yolu:** Kick
automático de madrugada, antes de pasar a Fritz y Franco (Kick borra los directos a los 7 días).

### Kick de madrugada (CLIP-181, 2026-12-31)

Solo código: nada instalado. `legacy/backend/app/directos/kick_noche.py`, dentro del turno de la 1:30.

- **Qué procesa:** los directos grabados de los canales de Kick propios y activos de cada cliente que ya está en la nube (`DIRECTOS_TRAER`). Con Yolu no
  hace nada: no tiene Kick. Se apaga por canal en *Administrar fuentes*.
- **Cupo:** el mismo de 4 directos por cliente y noche. Kick va primero, porque caduca; los de menos de 10 minutos no gastan cupo y los de menos de 3 se omiten.
- **No repite** lo procesado, lo que descartó el operador ni lo que ya se grabó desde TikTok a la misma hora (la mitad o más). Lo demás se ve en Fuentes.
- **Fallos:** Kick sin respuesta, 3 intentos y correo; sin espacio, queda para otra noche y correo; lo cortado o fallido se retoma una vez.
- **Limpieza (CLIP-179):** incluye estos originales. Sigue apagada.
- **Prueba en la máquina de AWS:** un directo de 16 minutos bajó completo (1080p, con audio, 666 MB) en 47 segundos. Con 8,3 GB libres caben unas 2 h 30 min por directo; uno más largo avisa por correo.

### Las dos primeras noches (2026-12-31 y 2027-01-01)

- **Forzada (19:50 a 22:37):** 2 directos, 3 h 40 min de video, 9 partes, sin errores: 68 clips, 34 recomendados. Procesar tomó unos 44 minutos y se apagó sola.
- **Programada (1:30 a 1:33):** se encendió sola, no había nada nuevo y se apagó. Aún no ha procesado directos en el encendido de la 1:30.
- **Problema 1, lentitud (resuelto, CLIP-182):** `directo_tio_yolu_tioyolula1_20261231_181336` tardó 2 h 18 min en prepararse: se recodificó entero, casi 1 h por
  cada 30 min de video. La resolución no cambiaba: TikTok solo cambió la configuración del códec. Además, la máquina está en modo de créditos `standard` y sin
  créditos queda frenada (`vmstat`: 76-79 % de CPU retenida).
- **Problema 2, disco:** quedaron 3,4 GB libres. Para unir un directo se exige 5 veces su tamaño, y el borrado de originales (CLIP-179) sigue apagado.

### Unir sin convertir (CLIP-182, instalado el 2027-01-01)

- Si todos los tramos son H.264 y miden lo mismo, `nube._a_mp4_copiando` los une sin recodificar; `unir_flv.configuracion_adentro` escribe en cada cuadro clave la
  configuración que le toca. Con medidas distintas, o si algo no cuadra, se recodifica como antes.
- **No delegarlo en ffmpeg** (`h264_mp4toannexb`): con el 6.1 de la máquina se pierden los cuadros que siguen al cambio. En la PC, con uno más nuevo, no se notaba; lo
  detectó el CI de ARM.
- **Medido en la máquina:** un directo de 1 h 17 min, bajado y listo en 1 minuto. 30 min de video pesan 247 MB en vez de 685 MB. En la PC, los 45.006 cuadros de un trozo
  son idénticos al original.

### Editar un clip en la nube (CLIP-183, construido el 2027-01-01, sin instalar)

- **Qué pasaba:** guardar una edición esperaba a que el clip se volviera a cortar. CloudFront deja de esperar a los 60 s y los
  cortes reales tardaron 76 y 92 s: el trabajo terminaba, pero la página mostraba un error. Además, dos ediciones a la vez del
  mismo trozo se pisaban y se perdía la primera.
- **Cómo queda** (`services/recortes.py`): la edición responde enseguida y el corte sigue en un hilo. La tarjeta muestra
  "re-cortando", se actualiza sola y mientras tanto ese clip no se puede aprobar, descartar ni volver a editar (409).
- **Sin pisarse:** los datos se vuelven a leer al terminar el corte y todo lo que los cambia pasa por un mismo candado.
- **Si falla o se reinicia Clipeo:** se corta en una carpeta aparte y se cambia al final, así que el clip queda como estaba. El
  motivo sale en la tarjeta. Si estaba aprobado, hay que aprobarlo de nuevo.
- **Apagado:** un corte en marcha cuenta como trabajo, así que la máquina no se apaga sola, y la limpieza no borra su original.
