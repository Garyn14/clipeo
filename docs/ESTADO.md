# Estado del proyecto

> Memoria compartida entre sesiones. **Actualizar al cerrar cada ticket.**
> Última actualización: 2027-01-01 (CLIP-183: editar clips en la nube)

## Ahora

- **Clipeo a la nube, un cliente por vez (empieza Yolu; plan y costo en [`docs/NUBE.md`](NUBE.md)).** Etapa 0 casi completa
  (CLIP-170) y **etapa 1 integrada**: usuario y contraseña del panel (CLIP-172, `python -m herramientas.acceso`) y servidor Linux
  (CLIP-173, `infra/servidor/`). **Etapa 2 en curso** (CLIP-174): permisos, aviso de gasto, máquina
  (`infra/aws/maquina.py`; queda apagada), llave de Groq y página (`infra/aws/pagina.py`) creados y probados. El botón de encender
  (`infra/aws/encender.py`), la contraseña de la nube y la copia diaria (`infra/servidor/respaldo.py`) ya están. El operador ya entró por la página.
  **Falta para cerrar la etapa:** revisar el costo real tras una semana. **Etapa 3 en curso** (`NUBE.md`): parte 3A, cortar en Lambda,
  construida (CLIP-175). La 3B, traer los directos
  a la máquina (CLIP-176), desplegada el 2026-12-31; falta verla con un directo real. La 3C, trabajar sola de
  madrugada (CLIP-177), probada en la máquina con un directo corto; falta la primera noche real
  (2027-01-01, 1:30). Un directo real de 60 min dio 18 clips en 14 min. **CLIP-178** instalado el 2026-12-31: 1:30, 4 directos por
  cliente, se apaga al terminar, emergencia a las 4:00 y botón Apagar. **CLIP-179**: borrado de originales ya revisados, hecho y apagado.
  **CLIP-180** (100 % nube, la PC se retira): partes 5A (pase) y 5B (reconectar,
  tendencias, apagado) hechas; falta desplegarlas (antes del 24 de enero). La medición queda fuera de Clipeo: la lleva el CM. **5C** (subir
  videos de YouTube desde Fuentes) hecha, sin instalar. Sigue 5D: el pase de Yolu, con OK aparte. **CLIP-181**: Kick automático de
  madrugada, instalado el 2026-12-31; falta verlo con un directo real. **CLIP-182**: los directos se unen sin convertir (1 h 17 min en
  1 minuto), instalado el 2027-01-01. **CLIP-183**: editar clips en la nube sin errores ni cambios perdidos, construido sin instalar.
- **Al 2026-12-18 (V3, edición pieza por pieza; épica CLIP-134).** Método: cada herramienta se valida con 10 clips en
  contraste (carpeta en `stream_data/_v3_*`, ignorada por git) y el operador elige; solo después se integra, con OK aparte.
  - CLIP-136 título con voz de fan: integrado (Tío Yolu y Franco Vidal; Fritz sigue CLIP-119 hasta el 31/12). Finalizada.
  - CLIP-138 pantalla partida: **aprobada solo para fuente horizontal** con dos caras (en los directos verticales no rinde).
    Contraste con el podcast de Fritz Sport (2026-12-21) y **OK a la integración**: `edicion_video/partida.py`, interruptor
    *Pantalla partida* en el panel; plantilla de montaje por canal en `config/pantalla_partida.yaml`. **Integrada** (PR #130).
  - **CLIP-144 foto abajo (2026-12-22):** el operador aprobó los dos modos (todo el clip / solo al nombrarlo). **Paso 1
    desarrollado:** en Revisión → Editar se elige un cuadro del mismo video, se recorta y se decide cuándo se ve
    (`edicion_video/imagen_abajo.py`, interruptor *Foto abajo*). Solo video horizontal. **Sigue:** que el operador la use en
    clips reales; el paso 2 (el sistema propone la foto y él aprueba) necesita su OK aparte.
  - **CLIP-126 / CLIP-145 logo ajeno (2026-12-22):** diagnóstico hecho: TikTok restringió 11 clips de Fritz por "no original"
    y 10 llevan el logo de PRISM Live de la grabación. El operador eligió **difuminarlo**. Desarrollado: se detecta PRISM y
    Kick una vez por directo y se difumina en cada clip (`edicion_video/logo_ajeno.py`, interruptor *Difuminar logos
    ajenos*). **Sigue:** comparar cuántos clips nuevos de Fritz salen restringidos frente a los de antes.
  - **Radar de crecimiento (2026-12-22):** TikTok de Yolu pasó de 96 mil a 1,7 M de vistas; su YouTube sigue en mediana 80.
    **E-01 en stand by** (texto de Clipeo en TikTok · Yolu, CLIP-150); E-02 a E-04 sin OK (`docs/crecimiento/RADAR_2026-12-22.md`).
  - **CLIP-156 grabar directos en la nube (2026-12-26):** el spike CLIP-155 probó que TikTok deja grabar desde AWS.
    Desarrollado: con la PC apagada graba AWS y el panel lo descarga al prenderla (selector Automático / Solo PC / Solo
    nube y límites en Directos). Instalado en AWS el 2026-12-26.
    **Primeros directos reales el 2026-12-27:** 6 de Yolu (2 de @tioyolula1, 67 min; 4 de @yordy.picn, 43 min).
  - **CLIP-163 Groq combinado (2026-12-29, PR 161):** la transcripción sale con dos modelos de Groq; Colab queda de
    respaldo y la PC nunca transcribe. Probado con el directo de @tioyolula1 del 28/12 17:03 desde el panel (7 clips).
  - **CLIP-166 nombres con prueba (2026-12-29):** el juez cita la frase que prueba cada nombre y el código la verifica;
    sin prueba va el papel ("su trabajador") y la revisión avisa. Corregir un nombre en el título lo corrige también en
    las descripciones. Personas y cuentas en `personas:` del nicho (hoy solo `tio_yolu`). @somos.la.1 y @yordy.picn
    no tienen una sola persona (operador, 2026-12-30): se deduce por el contexto, con aviso, o va el papel. Comparación: `docs/calidad/NOMBRES_CLIP-166.md`.
  - **CLIP-168 / CLIP-169 clips frenados por TikTok (2026-12-30):** TikTok no recomienda en "Para ti" 18 de 95 clips de Yolu y
    17 de 74 revisados de Fritz. Causa sin demostrar: el logo de PRISM (CLIP-126) sale parecido en frenados y libres, así
    que esa explicación perdió fuerza. `investigacion.restringidos` importa la revisión de TikTok Studio y
    `investigacion.aprendizaje` deja fuera los frenados. La revisión es manual: hay que actualizarla.
  - **CLIP-161 directos en pedacitos (2026-12-27):** los 4 de @yordy.picn quedaron en 147 trozos porque TikTok cambió la
    resolución cada pocos segundos. Ahora el trozo sigue abierto y se convierte a una sola resolución; sin cambios, se copia
    tal cual. `nube.rearmar` une los que ya se habían guardado así; los pedacitos quedan en
    `data/papelera/directos_en_pedacitos` (preguntar antes de borrarlos).
  - **CLIP-162 lista de directos (2026-12-27):** rediseño aprobado con maqueta. Una fila por directo (miniatura, duración,
    estado, clips), agrupada por día y con filtros; el video se ve en el panel; se procesan todos los trozos o los elegidos
    (`procesar.flag` ahora guarda cuáles); avisa si la transcripción está apagada. Estados en `app/directos/lista.py`.
  - **CLIP-160 revisión diaria de la cola (2026-12-27, todos los clientes):** una vez al día por cliente con cola, la IA
    (Claude Code, nunca la API) relee título, resumen y fecha de los clips pendientes y adelanta los que no pueden esperar, cada
    tema con su vencimiento. Orden: lo que puso el operador, luego un tema sí y un clip normal no. Lo ordenado o quitado a mano no
    se toca. El motivo y *revisar temas ahora* están en Publicaciones. Si la IA falla, la cola queda igual (3 intentos al día).
    `agentes/revision_cola.py`, hilo `services/revision_cola.py`, `REVISION_COLA_MOTOR=0` lo apaga. No adelanta acusaciones a personas con nombre. Prueba con una copia de la
    cola de Yolu: 178 clips, ~13 s y ~17.600 tokens; eligió entre 3 y 7 según la corrida, y al día siguiente mantiene los elegidos.
    Se activa al integrar y reiniciar. **Falta:** sumar "lo que está pegando" cuando haya más mediciones.
  - **CLIP-159 ejemplos propios para el juez (2026-12-27, solo Yolu):** `investigacion/tio_yolu/ejemplos_propios.yaml`, 3 clips
    que rindieron y 7 que no. Acierto 0,54 → 0,60; precisión 0,57 → 0,66; recall 0,67 → 0,60. Corrige la línea base de
    CLIP-158, que salía favorecida. Se activa al integrar; revisar con clips nuevos a mediados de enero de 2027.
  - **CLIP-158 casos de Yolu en la evaluación (2026-12-27):** 43 casos (`evaluacion/casos/tio_yolu.yaml`) y línea base en
    `docs/calidad/LINEA_BASE_YOLU.md`: acierto 0,61, recall 0,79, precisión 0,62 (favorecidos, ver CLIP-159). El juez no reconoce los que no rinden.
    **Sigue:** mostrarle los clips propios que mejor y peor rindieron, y activarlo solo si mejora estos números.
  - **CLIP-157 aprender de los clips, entrega 1 (2026-12-27):** el panel mide solo cada clip publicado en TikTok y YouTube a
    los 2 y a los 7 días (`investigacion/medicion_auto.py`, hilo `services/medicion.py`, `MEDICION_MOTOR=0` lo apaga); se ve
    en Negocio. Al descartar se elige la razón con un clic (`motivo` en `correcciones.jsonl`). **Sigue la entrega 2:** casos de
    Yolu en la evaluación y ejemplos propios para el juez. Plan: `docs/PLAN_APRENDIZAJE_Y_LIMPIEZA.md`.
  - **CLIP-127 temas del momento (2026-12-27):** el juez marca los clips que pierden valor si esperan (un robo en curso, una
    fecha que está por llegar), solo en videos grabados hace 7 días o menos. En Revisión salen con 🔥 y *Publicar primero* ya
    marcado; el operador lo cambia si quiere. Al aprobar van al inicio de las 3 colas y, si en 4 días no salen, vuelven a su
    lugar. También se pone o se quita en Publicaciones. Contraste con 4 directos de Yolu: 6 de 33 momentos marcados, todos
    correctos. **Integrado (PR 146) y activo;** los 11 clips de Navidad y del robo que ya estaban en la cola de Yolu se
    adelantaron el 27/12. Falta ver las marcas en un directo nuevo. `medir_publicados` compara sus vistas a las ~48 h con las del resto.
  - **CLIP-152 "Nuevo cliente" (2026-12-22):** formulario en la portada que crea perfil básico, entidad, cuentas y fuentes
    desde `legacy/contexto/plantillas/nicho.yaml`. No activa nada; Ajustes del cliente lista lo que falta.
  - **CLIP-151 identificar clips de TikTok (2026-12-22):** el enlace automático lee todo el perfil y, si varios borradores
    duran lo mismo, reconoce el clip por la portada. A ciegas: Yolu 69 de 69, Fritz 76; ninguno equivocado.
  - **CLIP-147 / CLIP-148 panel por cliente (2026-12-22):** el panel abre en una **portada** con un cuadro por cliente. Dentro
    (`/c/<nicho>/…`) todo sale filtrado y el menú permite cambiar de cliente; "Todos" conserva las direcciones de siempre y
    "Nueva corrida" pasó a `/nueva`. **Ajustes del cliente** (cuentas, horarios, tope, marca) queda aparte de **Configuración
    general**. Nombre, orden y "en pausa": `legacy/config/clientes.yaml`. Es orden, no seguridad: sin contraseña.
    **CLIP-149:** cada cliente puede fijar sus herramientas de edición (Ajustes del cliente); sin valor propio usa el
    general. Se guarda en el `.env` como `EDICION_<HERRAMIENTA>__<nicho>`. Falta, en otro ticket: "Nuevo cliente".
    Propuesta: `docs/spikes/CLIP-106.md`.
  - **CLIP-129 / CLIP-146 calidad de imagen (2026-12-22):** la mayor pérdida está en la fuente (directos de TikTok en 640×1280).
    CLIP-146 baja bien los verticales y sube la calidad del corte (CRF 20). Falta ver con un directo al aire si TikTok ofrece
    más calidad. Detalle: `docs/spikes/CLIP-129.md`. **Cerrado el análisis (2026-12-27):** comparado con otras
    cuentas, el límite es la fuente; enfocar al agrandar no compensa.
  - CLIP-137 ampliado por el operador a **tipografía de marca** (Anton en dos niveles, contorno negro, emojis a color, comillas
    tipográficas, color por cliente; inspirado en @sinmasquedecir.pe). Contraste listo en `stream_data/_v3_tipografia/`
    (rojo propuesto para Tío Yolu), **esperando la elección del operador**. Nota técnica: el emoji de Windows 10 no tiene 🥹
    (se usa 🥺); al integrar conviene un juego de emojis libre (Twemoji/Noto) para que salga igual en cualquier máquina.
    **Pendiente en Jira** (el conector se desconectó el 2026-12-18): renombrar CLIP-137 y comentar el alcance ampliado.
  - CLIP-137 **aprobada** (rojo para Tío Yolu; Jira ya actualizado). CLIP-139 titular de apertura **aprobado como herramienta
    opcional** (por clip: todo el clip / apertura / sin título). CLIP-140 subtítulos **descartado**.
  - CLIP-141 montaje **en pausa** (redefinido como gancho de resultado). CLIP-142 **aprobado**: placa final y marca de agua
    discreta, ambas opcionales. Validación de herramientas terminada; **siguiente: integrar 137/138/139/142 al cortador**
    (paquete de desarrollo, con OK del operador).
  - **Diseño técnico listo** para integrar las herramientas: `docs/v3/DISENO_HERRAMIENTAS.md`. **Espera el OK del operador**
    (placa en la mitad o en todos; Fritz después del 2026-12-31 o ya).
  - **Marca aprobada (2026-12-19):** `NandoClips` + jerga, sin el creador (Vacilón, Chamba; Franco queda fuera por ahora). Distintivo y color son **de la cuenta**, que puede llevar varios clientes. Aplicada en YouTube y
    Facebook de Yolu y Fritz; en TikTok, el 2026-12-27 (**CLIP-143**).
  - **Herramientas de marca integradas en el cortador** (PR #128, integrado el 2026-12-19): título y
    marca de agua (logo "sticker", abajo a la derecha) para Vacilón, placa construida pero **apagada**, un interruptor por herramienta en Configuración y edición
    en Revisión que conserva el estilo (antes lo perdía, y en clips de directos fallaba). Diseño y reglas:
    `docs/v3/DISENO_HERRAMIENTAS.md`. Sigue: contraste de pantalla partida con 10 clips horizontales de Fritz (CLIP-138).
  - **Logo en los perfiles (2026-12-20):** foto y portada nuevas en YouTube y Facebook, y foto en TikTok, de Vacilón y Chamba,
    verificadas. Detalle en `docs/crecimiento/BITACORA.md`.
- **Al 2026-12-16.**
  - **CLIP-131 (evaluación Groq vs Colab):** hecha en dos rondas (21 trozos, 152 clips); informe en
    `docs/calidad/GROQ_VS_COLAB_2026-12-15.md` (PR #111) y evidencia en el ticket. **Decisión del operador:** los dos
    motores quedan configurables; Groq como base (activo hoy), Colab para material de varias voces o cuando haga falta
    marcar hablantes. Relleno de huecos, audio limpio y prompt de vocabulario: descartados por ahora (el relleno sería
    un ticket aparte, con filtro y opcional).
  - **CLIP-132 Finalizada** (PR #112): con Groq, el texto de cada línea se arma con la lista de palabras (antes cortaba
    palabras en la tilde y perdía puntuación y números: 278 → 0 en 21 trozos). Solo afecta a lo nuevo.
  - **Pendiente del operador:** volver a descomentar `CLAUDE_CODE_OAUTH_TOKEN` (y reiniciar `levantar`) cuando la otra
    cuenta tenga cupo; mientras esté comentado vuelve el riesgo de la sesión de 8 h. No aprobar los clips de la sesión
    de prueba `20261215_182532` (duplicado con Colab). Sesiones de directos del 15/12 sin terminar (fallaron por el
    límite de Claude): reanudar desde la web cuando haya cupo.

- **Al 2026-12-15.**
  - **CLIP-130 integrado** (PR #108, En revisión): selector `TRANSCRIPCION_MOTOR` = `colab` | `groq` en
    Configuración → Transcripción (se relee en cada trozo). Groq: `whisper-large-v3`, ~15 s por trozo de 21 min,
    tiempos por palabra; **sin hablantes** (el Agente 0 se salta). La consulta de directos sigue en Colab. Se cierra
    con la demo: un video procesado con `groq` y Colab apagado.
  - **CLIP-131** (Por hacer, `calidad`, `operador`): evaluación conjunta Groq frente a Colab con sesiones reales
    para decidir el motor por defecto.
  - **Facebook:** los dos Reels que fallaron el 14/12 00:00 (caída de Meta) se reintentaron y quedaron encargados
    para el 16/12 00:00.
  - **CLIP-122 (Fritz):** primer contacto enviado el 14/12; el seguimiento está en el ticket de Jira.

- **Al 2026-12-14.**
  - **Cola en AWS:** Tío Yolu tiene publicaciones encargadas hasta el 4–5/01 (3 redes); **Fritz hasta el 20–21/12**
    (hay que procesar material esta semana, lo tiene el operador); Franco Vidal sin cola desde el 07/12 (anotado por
    el operador). Nada en cola en la PC.
  - **App de Google:** no está en "Testing". Las cuentas de YouTube se conectaron el 2/12 o antes y siguen publicando
    pasados los 7 días (en "Testing" el permiso habría vencido). CLIP-110 y CLIP-113 están Finalizada.
  - **Spike CLIP-128** (PR #105, integrado): transcripción en cascada Groq → CPU local, Colab manual. Implementado como
    selector en **CLIP-130** (ver arriba).
  - **En stand-by (decisión del operador):** CLIP-125 (edición v2), CLIP-126 (sanciones de TikTok por contenido no
    original), CLIP-127 (aprobar con prioridad), CLIP-129 (calidad de imagen), CLIP-121 (Yolu) y CLIP-123 (Wesma),
    y la marca (nombres, fotos, portadas, link unificado).
  - **CLIP-122 (Fritz):** borrador del primer contacto en Jira, mismo modelo que Yolu (DM de TikTok desde
    @nandoclips93 en Chrome - Clipeo). Espera el OK del operador al texto; al terminar, dejar abierta la cuenta de Yolu.

- **Al 2026-12-10 (cierre del día).** Todo integrado en `main`. Tickets **En revisión** que se cierran solos:

  | Ticket | Qué es | Se cierra cuando |
  |---|---|---|
  | **CLIP-118** | Aviso de directo en vivo desde AWS: `clipeo-vigia` cada 30 min, un correo por directo y solo con la PC apagada (latido cada 10 min, 25 min sin latido = apagada). Los objetivos los sincroniza el vigilante de la PC. | Llega el primer aviso de un directo real (criterio 5). |
  | **CLIP-119** | Memoria de Fritz con evidencia de lo publicado (`docs/calidad/APRENDIZAJE_2026-12-10.md`): `producto_y_precio` principal, medios a experimento, tipo nuevo `regateo_y_picardia`, títulos con picardía, `estilo_titulo: contorno` y 30–45 s. | Re-medición hacia el **2026-12-31** (confirmar o revertir los experimentos). |
  | **CLIP-120** | La sesión de Claude del pipeline usa el **token de larga duración** (`CLAUDE_CODE_OAUTH_TOKEN` en `.env`, ya puesto y verificado: `oauth_token`). Sin sesión: `AISinSesionError` (sin reintentos a ciegas) y correo por `clipeo-api` acción `alerta` → `clipeo-alertas`. | Un video o directo completo procesado con el token. |

  - **Causa del incidente (2026-12-09 y 2026-12-10):** la sesión de 8 h de Claude Code no se pudo renovar y el
    pipeline terminó con 0 clips sin aviso (directo de @elmatiwasi1 y video `eNvl_O5RVQc`). Los dos se recuperaron:
    4 y 17 clips. **El token vence alrededor del 2027-12-10:** renovarlo antes con `claude setup-token`.
  - **Spikes cerrados:** CLIP-116 (migrar a AWS: **no por ahora**, `docs/spikes/CLIP-116.md`) y CLIP-117 (aviso de
    directo, `docs/spikes/CLIP-117.md`). CLIP-114 ("alcanza para N días" con el tope diario) Finalizada.
  - **Comercial (Jira, etiqueta `comercial`; los datos de prospectos no van al repo):** CLIP-121 Tío Yolu, con un
    borrador de propuesta en el ticket (precio y modalidad los decide el operador; seguimiento 2026-12-11);
    CLIP-122 Fritz (2026-12-15); CLIP-123 Wesma, competencia de Fritz que escribió por DM (2026-12-12).
    **Nadie paga todavía:** Fritz y Yolu son prospectos.
  - **Perfiles:** Fritz y Yolu quedaron completos en YouTube, TikTok y Facebook (`docs/crecimiento/BITACORA.md`). En
    espera: marca (nombres, fotos, portadas) y link unificado.
  - **Siguiente (propuesto, sin OK todavía):**
    - ticket para limpiar `stream_data/` (más de 112 GB);
    - ticket para los huecos de la medición, **antes del 2026-12-31**: el enlace automático de TikTok solo lee los
      últimos 30 videos (de Fritz se midieron 12 de 58) y 7 cuentas externas ya no se pueden leer con yt-dlp;
    - primer radar de crecimiento y revisión de DMs;
    - decidir si @foresstclips y @zeclips_0 entran como referencias externas del nicho de negocios.

- **Al 2026-12-09 — Rol [Crecimiento] (CLIP-115, En curso).** Comercial + marketing activo, con autorización
  permanente sobre las cuentas propias (`CLAUDE.md` → *Rol [Crecimiento]*). Carpeta `docs/crecimiento/` (marca,
  perfiles, SEO, monetización, experimentos, bitácora) y **primer diagnóstico** (`docs/crecimiento/DIAGNOSTICO_2026-12.md`):
  YouTube · Fritz despegó con títulos de búsqueda y clips cortos; YouTube · Tío Yolu casi sin vistas (mediana 13);
  TikTok · Fritz rinde menos que con medios/polémica; Franco sin cola; marca dispersa; cliente 4 sin seguimiento.
  **Lo del operador:** elegir experimentos y tickets derivados. También: CLIP-114 (texto "alcanza para N días")
  creado, esperando OK; Reel de Tío Yolu reintentado (sale 2026-12-10 00:00).

- **Al 2026-12-07 (tarde) — toda la cola está en AWS; la PC ya no hace falta para publicar.**
  - **CLIP-113** (PR #91, integrado; Jira: En revisión): `PUBLICACION_PRESUPUESTO_ENCARGOS_S` (Configuración →
    avanzado) = segundos por revisión para subir clips al remoto; vacío = 120; **0 = sin límite**; se lee en cada
    revisión, sin reiniciar. Se puso en 0 de 12:10 a 15:43 (subida de ~166 videos, ~0,8 por minuto: lo limita la
    subida de internet) y volvió a vacío. **259 publicaciones encargadas en AWS** (hasta el 14–17/12), 0 en cola en
    la PC. Franco Vidal no tiene cola (hay que procesar material nuevo).
  - **CLIP-110: renovación de tokens en AWS probada en real** — YouTube · Tío Yolu y Fritz renovaron su token en AWS
    a las 14:20 (fecha de modificación de `/clipeo/cuentas/youtube/*`; sin leer valores). Lo enviado desde AWS entre
    12:20 y 15:50 quedó publicado/en bandeja (TikTok, YouTube y Facebook), DLQ 0. Pendiente: TikTok · Tío Yolu
    (token vence ~22:52) y si la app de Google está en "Testing". Con eso y el OK del operador, CLIP-110 y CLIP-113
    a Finalizada.

- **Al 2026-12-07 (mañana) — las 3 cuentas de Facebook publican desde AWS.**
  - CLIP-109 **Finalizada** (demo OK: con la PC apagada, AWS publicó 4 Reels de Tío Yolu a su hora). PR #79 (videos
    30 días en S3) y **PR #80** (encargos nuevos con presupuesto de 120 s por revisión: la subida de videos ya no frena
    al motor) integrados; `levantar` reiniciado.
  - **En remoto:** Facebook · Tío Yolu (id 9), Franco Vidal (id 8) y Fritz / zapatillas_peru (id 7), desde el
    2026-12-07. TikTok y YouTube siguen en la PC (CLIP-110). Detalle y reversión: `infra/aws/BITACORA.md`.
  - **Costos:** presupuesto **descartado**. La cuenta ya tiene un límite de gasto de US$20/mes del "proyecto" de la
    organización (cubre también al otro proyecto) y la etiqueta de costos no se puede activar desde esta cuenta. Si el
    operador ve un gasto raro, pide revisarlo y el agente lo consulta por servicio (`aws ce get-cost-and-usage
    --profile clipeo --region us-east-1`, solo lectura).
  - **Lo del operador:** revisar el primer Reel remoto de Fritz (hoy 10:20) y de Franco.
  - **CLIP-112 mínimo** (PR #82, desplegado 09:06): si un Reel no sale bien en AWS, o el Scheduler/la Lambda
    fallan, llega un **correo** al operador (tema SNS `clipeo-alertas`, suscripción confirmada); Publicaciones alerta
    en las cuentas remotas si `clipeo-dlq` tiene mensajes. IAM v3 aplicado por el operador. **Demo OK → Finalizada**
    (2026-12-07). Detalle en `docs/tickets/CLIP-112.md` e `infra/aws/README.md` §Alertas.
  - **CLIP-110** (PR #86, desplegado 10:08; cierra **CLIP-111**): TikTok y YouTube pueden publicar desde AWS. En
    remoto el token es de AWS (lo renueva allá; la PC no; sello `conectada_en`; al volver a local vuelve a la PC).
    Envíos largos: `verificando` + verificación cada 5 min. Jira: En revisión hasta la demo progresiva:
    1) TikTok · Tío Yolu una noche, 2) YouTube · Tío Yolu (antes: ver si la app de Google está en "Testing", que
    invalida el permiso cada 7 días), 3) el resto. **El operador eligió pasar todo de una (2026-12-07 11:13): las
    9 cuentas publican desde AWS.** TikTok · Tío Yolu ya publicó un borrador desde AWS (10:30). Pendiente de
    comprobar: la primera renovación real de tokens en AWS (YouTube en su primer envío; TikTok · Tío Yolu antes
    de las ~22:52) y si la app de Google está en "Testing".

- **Al 2026-12-07 — TRASPASO A OTRO AGENTE. Empezar aquí.** Publicación delegada, etapa 2 (CLIP-109).
  - **Dónde está:** CLIP-109 **implementado, desplegado en AWS y probado en real** (sin tocar Facebook). Código en la
    PR #75, **integrado el 2026-12-07** (Jira: En revisión hasta la demo). **Cada acción en AWS se anota en
    [`infra/aws/BITACORA.md`](../infra/aws/BITACORA.md)** (regla del operador: es el pase entre agentes; leerla
    antes de tocar AWS y actualizarla en el momento). Diseño y decisiones:
    [`docs/tickets/CLIP-109.md`](tickets/CLIP-109.md); operación de AWS: `infra/aws/README.md` (en esa rama hasta
    integrar). (Ver arriba: hoy las 3 de Facebook están en remoto.)
  - **Cuenta de AWS (la personal del operador, COMPARTIDA con otro proyecto):** id `316658061957`, plan **Paid**
    (~US$99,76 de créditos al 2026-12-06). Es **miembro de una organización de AWS** (administradora
    `738370936078`) con un SCP que **solo permite `us-east-2` (Ohio)**. El otro proyecto vive ahí mismo: stack
    **`dra-satipo-cuenta`** y el perfil `default` de la PC. **Nunca tocarlos ni usar el perfil `default`.**
  - **Perfiles de AWS CLI en esta PC** (AWS CLI 2.43, SAM CLI 1.174; ninguno guarda secretos en el repo):
    - `clipeo-admin`: sesión **temporal del operador** (`aws login --profile clipeo-admin`, la abre él en el
      navegador; vence en horas). Claude solo la usa, con OK del operador, para cambiar las políticas IAM de Clipeo.
    - `clipeo`: asume el rol **`clipeo-deployer`** (desde `clipeo-admin`). **Todo el trabajo de Claude en AWS va con
      `--profile clipeo`**: solo ve y toca recursos `clipeo-*` en `us-east-2`; comprobado que se le niega ver el stack
      del otro proyecto, usuarios IAM, parámetros SSM y grupos de logs ajenos.
    - `clipeo-pc`: **pendiente, lo crea el operador** (usuario IAM con un solo permiso: invocar `clipeo-api`). Es la
      llave permanente con la que el backend publica en remoto.
    - Desde Python, la sesión de `aws login` necesita `botocore[crt]` (ya instalado en esta PC).
  - **Lo desplegado** (stack `clipeo-publicacion`): Lambdas `clipeo-api` y `clipeo-publicador` (Python 3.13, arm64),
    DynamoDB `clipeo-encargos`, bucket privado `clipeo-videos-316658061957`, Scheduler (grupo `clipeo`), cola
    `clipeo-dlq`, roles `clipeo-*-rol` con el límite `clipeo-boundary` (v2); bucket de artefactos
    `clipeo-sam-316658061957`. Desplegar: `python infra/aws/empaquetar.py` y `sam deploy` desde `infra/aws`.
    Prueba de humo real: `python infra/aws/humo.py` (cuenta ficticia, no toca Facebook).
  - **Lo del operador (en este orden):**
    1. ~~Confirmar que la organización de AWS es suya~~ **Confirmado el 2026-12-07** (quien la administra puede entrar; ahí irán los
       tokens de las Páginas). Preguntado y aún sin respuesta: no pasar ninguna cuenta real a remoto sin esto.
    2. ~~`clipeo-pc`~~ Hecho el 2026-12-07: usuario creado por Claude (opción A), llave y perfil del operador, comprobado.
       `PUBLICACION_REMOTO = aws` puesto y `levantar` reiniciado.
    3. ~~Integrar el PR #75~~ (hecho 2026-12-07).
    4. **Demo en curso:** Facebook · Tío Yolu (NandoClips-yol, cuenta id 9) **en remoto desde el 2026-12-07**. Con la PC
       apagada, AWS publicó 4 Reels a su hora (00:50, 02:50, 04:50, 06:50), conciliados al prender (detalle en
       `infra/aws/BITACORA.md`). **Demo OK del operador (2026-12-07) → CLIP-109 Finalizada.** Rama `clip-109-ciclo-videos` (videos 30 días en S3 + bitácora) con PR pendiente de integrar.
    5. Presupuesto: Billing → Cost allocation tags → activar `proyecto`; Budgets → `clipeo-mensual`, US$1, filtro
       `proyecto=clipeo`.
  - **Lo del agente:** cuando el operador avise, comprobar el perfil `clipeo-pc` (solo identidad, sin leer llaves),
    acompañar la demo (leer la cola y `clipeo-encargos`, no capturas en bucle) y, con su OK de la demo, CLIP-109 →
    Finalizada y cerrar con un PR de docs. Luego, con OK: **CLIP-110** (TikTok/YouTube remotos, conexiones con dueño
    único), **CLIP-111** (volver a local sin código; hoy el token queda en SSM si al volver a local queda algo en
    curso), **CLIP-112** (alertas sobre `clipeo-dlq`, `sin_confirmar`, guía de operación, corte cuenta por cuenta).
  - **Ojo:** la rama de trabajo local tiene datos de uso sin commitear (`legacy/investigacion/*`,
    `legacy/contexto/eventos/*`): son del operador; solo se suben en un PR de datos cuando él lo pide.
  - **Stand by:** CLIP-75, CLIP-22, CLIP-16/17, re-medir Fritz; prospecto de zapatillas (cliente 4).

- **Al 2026-12-06** — Publicación delegada (publicar con la PC apagada), etapa 1 lista.
  - **CLIP-107 · duración de cada candidato en Fuentes** (PR #71): Finalizada.
  - **CLIP-87 · spike** (PR #72): Finalizada. Aprobada la **opción E, publicación delegada en AWS serverless**: la PC
    decide la hora y el remoto solo ejecuta "publica esto a esta hora" (`docs/spikes/CLIP-87.md`). Ajuste del
    operador: **migración progresiva cuenta por cuenta**; lo local no se apaga hasta que la nube esté 100 % probada.
  - **CLIP-108 · etapa 1** (PR #73): Finalizada. Cada cuenta tiene `ejecucion` `local` (por defecto) o `remoto`
    (fila "Publica" en Publicaciones); en remoto la cola se encarga sola con su hora (estado `encargada`). Solo hay
    remoto **simulado** (`PUBLICACION_REMOTO=simulado`, solo cuentas simuladas). **Las 9 cuentas reales siguen en
    local.**
  - Siguió CLIP-109 (ver arriba): se usó la cuenta de AWS que el operador ya tenía, con Clipeo aislado.

- **Al 2026-12-05** — Publicación en 3 plataformas para los 3 clientes; Directos cerrado.
  - **CLIP-101 · Facebook Reels** (PR #67 y #68): Finalizada. App de Meta "Clipeo Publicador" en modo desarrollo,
    Facebook Login para empresas (`FACEBOOK_CONFIG_ID` en `.env`; App ID y secreto los carga el operador). Una
    **Página por cliente**, todas en el mismo Facebook del operador; al conectar se elige la Página (si hay varias, el
    panel pregunta). Al volver a autorizar en Meta, dejar marcadas **todas** las Páginas de clientes (si se desmarca
    una, pierde el acceso). Token de Página sin vencimiento. Solo clips de 3 a 90 s.
  - **CLIP-104 / CLIP-105** (Finalizadas): Páginas **NandoClips-zpt** (Tío Fritz), **Nandofranclips** (Franco Vidal) y
    **NandoClips-yol** (Tío Yolu), conectadas y con Reels publicados. Las colas de Facebook se llenaron una vez a mano
    con lo pendiente de TikTok (Fritz y Yolu completas; Franco, 5 ya publicados en TikTok).
  - **CLIP-102 · Tope diario por cuenta** (PR #69): Finalizada. `max_por_dia` por cliente y plataforma (vacío = sin
    tope); cuenta envíos por horario y a mano del día de Lima; el panel lo edita ("Tope diario") y la estimación lo
    respeta. Hoy las 9 cuentas están en **5 al día** con horarios en las 24 horas (2 h mínimas entre envíos).
  - **CLIP-103 · Directos de TikTok por la sala de la api-live** (PR #66, hotfix): Finalizada. yt-dlp dejó de encontrar
    el roomId; se graba por `m.tiktok.com/share/live/<sala>/` y la api-live (status 4) dice cuándo terminó.
  - **Directos (CLIP-88/89/90)**: Finalizadas con la demo del operador (live real de Tío Yolu grabado y procesado).
    Para dejar de escuchar una cuenta sin borrarla: desmarcar **Vigilar** en Directos.
  - **Por hacer (al 2026-12-05):** CLIP-107 (cerrado el 12-06) y CLIP-106 (spike: entrada por cliente y
    configuración global vs. por cliente). El spike CLIP-87 se retomó y cerró el 12-06.
  - **Negocio:** un posible cliente 4 (tienda mayorista de zapatillas, contacto entrante por TikTok) en conversación;
    propuesta enviada (primer mes de prueba con tope de clips mensual). Si acepta: alta como cliente, sus lives en
    Directos y sus 3 plataformas.
  - Franco Vidal sin clips en cola de TikTok/YouTube: decisión de negocio del operador, no es un fallo.

- **Al 2026-12-04** — Tickets sueltos posteriores al S19, todos integrados:
  - **CLIP-92** no regrabar tras Detener y **CLIP-82** aviso de momento repetido (PR #59): Finalizadas.
  - **CLIP-96/97** memoria refinada con evidencia (PR #61): Fritz con umbral de fuerza 4 y dos hallazgos nuevos;
    Franco sin cambios (pocos publicados). La palanca principal no es la memoria sino el volumen y la constancia de
    publicación y el material de medios/polémica (`docs/calidad/REFINAMIENTO_2026-12.md`). Re-medir Fritz en 3–4
    semanas contra mediana ~700 vistas; refinar Franco con ~30 publicados.
  - **CLIP-98/99 · Cliente 3 Tío Yolu** (PR #62 y #64): perfil `tio_yolu` (solo viralidad, umbral 4), entidad, memoria
    (`investigacion/tio_yolu/referencias.yaml`), fuentes (canal TIO YOLU) y cuentas propias **TikTok @nandoclips08** y
    **YouTube nandoClips 🔴 (@nandoClips-q5q)**, conectadas en Publicaciones. Demo OK (borrador en la bandeja de TikTok
    y primer Short público el 2026-12-03). Primer lote: 2 videos; video 2 revisado, **video 1 (25 clips) por revisar**.
    Hallazgo: el juez aprueba clips de tipo "ninguno" con fuerza 4 → propuesta "ninguno = fuerza máx. 3" en la memoria
    de Yolu, a decidir por el operador. Matiwasi tiene casi 18: sin cambios en las reglas por ahora.
  - **CLIP-100** horarios de publicación editables en las 24 horas (PR #63): de noche (22:00–07:59) solo se publica
    en horas marcadas; un horario atrasado de día se cubre hasta el siguiente. Siguen las 2 h mínimas entre envíos.
  - **CLIP-101 · Facebook Reels**: ver 2026-12-05 (Instagram Reels como posible siguiente).
  - Datos de uso locales sin subir (PR de datos solo cuando el operador lo pide).
  - Colab: el túnel gratuito de Cloudflare a veces responde 429 al abrirse; volver a ejecutar la celda tras 1–2 min o
    cambiar de entorno de ejecución.

- **Al 2026-12-02** — S19 integrado (PR #54). OK del operador a CLIP-84 (rediseño) y CLIP-85 (Publicaciones por
  cliente). **Directos (CLIP-88/89/90) en stand by** hasta que haya cuentas en vivo para probar; la verificación de
  "en vivo" por Colab ya funciona. Tickets sueltos: **CLIP-91** Colab reejecutable (Finalizada), **CLIP-93** Kick con la
  API web nueva (PR #56; probado con el lote de 7 videos de Fritz), **CLIP-94** canales de medios agregados (Franco 7,
  Fritz 5; Finalizada), **CLIP-95** editar horarios de publicación por cliente y plataforma (Finalizada). Sin el cambio
  de búsqueda por palabra clave (rama `feat/medios-por-busqueda`, no integrada) los noticieros grandes traen poco:
  Fuentes solo ve sus últimos 15 videos. **Siguiente:** CLIP-92 (no regrabar tras Detener) y CLIP-82 (aviso de momento
  repetido). Stand by: spike de despliegue (CLIP-87). Descartado: publicar a las 22-23 h.
- **S19 en revisión** (rama `sprint/S19`, `docs/sprints/S19.md`; trabajado de noche con el OK del operador del
  2026-11-25): **CLIP-84** rediseño del panel (identidad "sala de control", barra lateral con estado de Colab y de la
  cuenta de Claude), **CLIP-85** Publicaciones por cliente, épica **L1 · Directos (CLIP-86)** v1 con **CLIP-88/89/90**
  (vigilar cuentas de TikTok por cliente, grabar en trozos, cada trozo al pipeline, sección Directos; probado con un
  live real) y **CLIP-87** spike de despliegue de la publicación (recomienda VM Oracle Always Free). **Siguiente:**
  demo del operador y verificar `/live/check` desde Colab después de integrar. Jira: CLIP-84…90 en En revisión.
- **S18 cerrado** (PR #52) y **CLIP-83** (perfiles de cuenta de Claude, PR #53) integrados el 2026-11-24. El
  pipeline usa el perfil **gtadescribo** (`AI_CLI_PERFIL` en `.env`): la sesión por defecto de la PC tenía guardada la
  credencial de otra cuenta, sin cupo semanal.
- **Foco:** clips de calidad (ver `docs/ROADMAP.md` v0.5: Fase 1 hasta S13). Lo demás es secundario.
- **Piloto de referencia:** `v1_full`, en `legacy/` desde CLIP-23 (ver `docs/DIAGNOSTICO_V1_FULL.md`).
- **S17 · Negocio cerrado** (OK del operador 2026-11-21, PR #49; `docs/sprints/S17.md`): pestaña **Negocio** con vista
  global y minidashboard por cliente y mes. **Actualizar** lee todas las cuentas del cliente (yt-dlp, solo lectura) y
  guarda una foto en `data/negocio/` (fuera del repo); `python -m investigacion.negocio actualizar|reporte <nicho>`.
  Primera lectura: nov 14 videos / 3.107 vistas vs oct 15 / 206.809. **Siguiente:** CLIP-75 (seguidores) y la idea del
  operador de una **lectura resumida en un párrafo** por cliente (por definir con el analista).
- **Tickets sueltos cerrados (OK del operador 2026-11-21, todos en Finalizada):**
  - **CLIP-70 · Fuente Kick** (directos grabados de canales propios, PR #42): primera sesión de Kick procesándose bien.
  - **CLIP-71 · Candidatos dinámicos** (PR #46): la lista de Fuentes es el resultado de la última búsqueda
    (`fuentes_busqueda.json`), rango por defecto **último día**; lo pendiente de búsquedas anteriores o canales
    quitados va a un aviso plegado ("anteriores"); botón **Descartar** (lo descartado por el operador no vuelve).
    "Ya visto" no bloquea: solo lo procesado / procesando / con error / descartado por el operador.
  - **CLIP-72 · Plataforma en cada video** (PR #47): etiqueta YouTube / Kick / dominio, deducida del link.
  - Quedan 19 anteriores del canal quitado "Fritz Sport" en el aviso plegado: el operador decide si los procesa o
    descarta.
- **Cómo retomar** (otra conversación o cuenta): leer `CLAUDE.md` (incluye *Acuerdos de trabajo* y *Operar Jira*),
  este archivo, `docs/OPERACION.md` y `docs/CUENTAS.md`. Datos locales (`.env`, `cuentas.local.yaml`, `data/`) viven
  en la PC del operador.
- **S16 cerrado** (OK del operador 2026-11-21, PR #40): el juez conoce el **objetivo del cliente** (viralidad + venta)
  y da dos notas, viral y comercial (prueba a ciegas: aprobados del operador en prioridad 1/13 → 10/13); los
  **links de TikTok se enlazan solos** al medir (`medir_publicados`, perfil público `@nandoclips93`).
  **Siguiente:** uso real y medición semanal; validar con audiencia si los clips de nota comercial alta rinden;
  cierre de la Fase 1 hacia el 3-12 (`python -m investigacion.cierre_fase1 zapatillas_peru`). Si el operador
  reporta algo, se abre ticket.
- Pendiente del operador: pegar a mano el link ambiguo `…/video/7709979536863235329` (probable `clip_c001_02` del 19-11).
- **Jira al día (2026-11-21):** CLIP-60…74 en Finalizada (CLIP-75 por hacer); épicas cumplidas cerradas: CLIP-5 (F0), CLIP-6 (Q1),
  CLIP-7 (Q2), CLIP-8 (Q3, con CLIP-27 hecho en el S5 y CLIP-28 en el S13) y CLIP-9 (Q4). Siguen abiertas CLIP-10
  (Q5: falta volumen medido y el primer ajuste de memoria), CLIP-26 (Q6) y las secundarias CLIP-11/12 (con CLIP-16,
  17 y 22). El conector de esta sesión ve `personal-clipeo` con lectura y escritura.
- **Datos de uso real** (`legacy/investigacion/zapatillas_peru/`): se suben con git en PRs de datos (PR #45 el
  2026-11-21). Fuentes actuales: FRITZ SPORT (YouTube) y FritzSport (Kick); quitar los 4 noticieros fue intencional.
- **S14 y S15 cerrados** (OK del operador 2026-11-20; PRs #29, #33, #34, #37, #38): fuentes por cliente con página
  guiada, administración de fuentes con tipo desacoplado (YouTube, lista manual) y rol obligatorio, Colab de un solo
  paso (2:30, barra de progreso). Primera tanda real: video 1 → 15 clips (revisados y en cola); video 2 reintentado
  tras un reinicio de Colab; video 3 a cargo del operador.
- (histórico) **Sprint:** **S14 · Fuentes estáticas por nicho** (`docs/sprints/S14.md`, rama `sprint/S14`): CLIP-60…64.
  Panel → **Fuentes** → *Ejecutar* (manual, sin cron) revisa FRITZ SPORT y 4 noticieros, descarta lo repetido y lo que
  no menciona a Fritz, y deja candidatos para *Procesar*. Hoy hay 3 streams de FRITZ SPORT esperando (con Colab).
  Live/Kick: módulo futuro. 455 tests.
- S13 · Hablantes de TV y cierre de la Fase 1: integrado (PR #28).
- **S13 (detalle) · Hablantes de TV y cierre de la Fase 1** (`docs/sprints/S13.md`, rama `sprint/S13`):
  CLIP-28 (hablantes por rol en medios), CLIP-59 (`python -m investigacion.cierre_fase1 zapatillas_peru`).
  **Fase 1:** calidad 67% (6 de 9, falta llegar a 10 clips), aprendizaje 7 de 30 medidos; publicación y operación ✅.
  **Siguiente: 2 semanas de uso real** (generar, revisar, publicar con link) y volver a correr `cierre_fase1`.
- S12 · Operación estable: integrado (PR #27). Carpetas viejas de la raíz archivadas en `D:\clipeo_archivo\`
  (CLIP-57). Levantar: `python -m herramientas.levantar`. Guía: `docs/OPERACION.md`. La base de publicación está en
  `data/publicacion.db` (rutas en el `.env`).
- S11 · Control visual automático: integrado (PR #26).
- **Sprint:** S10 · Aprender de la audiencia **cerrado** (`docs/sprints/S10.md`, PR #24 integrado):
  CLIP-48 (medir publicados TikTok+YouTube), CLIP-49 (rendimiento por tipo), CLIP-50 (crédito al final) + arreglos
  posteriores al S9. 431 tests. S1–S10 cerrados.
- **Hallazgo:** YouTube Shorts casi sin alcance (0–38 vistas en 38 días) vs TikTok (116.900 el mismo clip).
  **Decisión del operador (2026-11-18): YouTube queda como espejo automático**; se reevalúa en un análisis futuro.
- **Pendiente del operador:** publicar desde la app los 4 borradores de TikTok del 18-11 (textos en el chat/panel);
  después Claude busca los links en el perfil y los enlaza en la revisión.
- **Rutina semanal:** `python -m investigacion.medir_publicados zapatillas_peru` y `python -m investigacion.aprendizaje
  zapatillas_peru` (en `legacy/`).
- Modelo SFace y caras de referencia **fuera del repo**: en otra máquina, descargar SFace (`legacy/edicion_video/assets/
  modelos/README.md`) y correr `python -m edicion_video.referencia_cara fritz <videos de su canal>`.
- **S15 propuesto (aprobado por el operador 2026-11-19; registrado en Jira como CLIP-66 y CLIP-67).** El conector puede perder
  el acceso a `personal-clipeo` al recargarse: si pasa, pedir al operador que lo reconecte.
  - **CLIP-66 · Administrar fuentes desde el panel, con tipo de fuente desacoplado** (solo YouTube implementado): ver,
    agregar (link → ID, nombre y últimos 5 videos antes de guardar), editar (activo, rol, nombre), quitar (conserva
    historial), palabras clave y sugerencias de `descubrir` con un clic. Cada tipo de fuente es una pieza que resuelve
    el link, lista videos recientes y dice si se pueden procesar; agregar una plataforma = registrar una pieza nueva.
    `fuentes.yaml` sigue siendo la fuente de verdad. Criterio clave: un tipo simulado recorre todo el flujo sin tocar
    el código común.
  - **CLIP-67 · Tipo de fuente "lista manual"**: pegar links de cualquier sitio que `yt-dlp` sepa descargar, sin
    búsqueda automática; quedan como candidatos y se procesan igual. Cubre plataformas sin forma de listar videos.
- **CLIP-65 · Colab de un solo paso: hecho** (`docs/sprints/S15.md`, rama `sprint/S15`). Una celda, barra de progreso,
  sin reinicio, listo en 2:30. Regla nueva: finalizar la sesión de Colab al terminar (una olvidada agota el cupo).
  Cuenta principal sin GPU el 19-11 por cupo; se usó la de respaldo (`cuentas.local.yaml`).
- **Jira resincronizado (2026-11-19):** los tickets CLIP-38…64 de S6–S14 no existían en Jira (el conector apuntaba a
  otro sitio). Se crearon con las mismas claves que el repo: S5–S13 en Finalizada, S14 (CLIP-60…64) en revisión.
  CLIP-35/36/37 de Jira se renombraron a su significado en el repo.
- Backlog de publicación (secundario, CLIP-12):
  - **TikTok automático de punta a punta:** los borradores enviados por la API (bandeja/"Actividad") **no se pueden
    terminar desde la web** (TikTok Studio muestra 0 borradores; verificado 2026-11-18), solo desde la app. La única
    vía oficial es la **auditoría de la Content Posting API (Direct Post)**; mientras tanto el operador publica desde la
    app con el texto que genera Clipeo.
  - **SEO por plataforma:** título, descripción y hashtags adaptados a TikTok vs YouTube Shorts (hoy son casi iguales);
    el crédito "Fuente: …" a veces queda antes de un hashtag.
  - **Publicación conectada (hecho 2026-11-18):** el panel usa `PUBLICACION_DB=D:\clipeoackend\publicacion.db` (ahí
    están las cuentas) y las credenciales del `.env` de la raíz. Nada se publicó solo entre el 12-10 y el 18-11.

## Histórico (S3–S6, se conserva como referencia; lo vigente está en «Ahora»)

### Tickets del S3

| Ticket | Tema | Estado |
|---|---|---|
| CLIP-29 | Fidelidad de la evaluación (pistas del detector + hablantes) | Hecho: casos re-exportados por el operador; línea base v2 medida |
| CLIP-30 | Memoria del nicho con datos de @nandoclips93 | Hecho: cambios 1–7 **aprobados** y aplicados en `referencias.yaml`; 10 casos etiquetados por audiencia (`evaluacion/casos/zapatillas_peru.audiencia.yaml`) |
| CLIP-31 | Dirección editorial MVP | Hecho: **demo aprobada por el operador (3/3 clips mejores)**; encendida por defecto (`DIRECCION_EDITORIAL=0` la apaga) |

Diseño técnico: `docs/sprints/S3.md`. Línea base: `docs/calidad/LINEA_BASE.md`.
En backlog: CLIP-27 (medios como fuente), CLIP-28 (transcripción/hablantes), CLIP-26 (Q6 onboarding), CLIP-16/17/22.

### Mediciones del juez (3 corridas c/u, resultados en `evaluacion/resultados/`)

| Escenario | Archivo | Etiqueta editor: precisión / recall | Etiqueta audiencia: precisión / recall / 10 publicados |
|---|---|---|---|
| A. Memoria anterior, sin dirección | `20261117_174956_zapatillas_peru.json` | 0,89 / 0,27 | 0,70 / 0,24 / 4,3 de 10 |
| B. Memoria anterior, con dirección | `20261117_184336_zapatillas_peru_direccion.json` | 0,88 / 0,31 | 0,69 / 0,27 / 4,0 de 10 |
| C1. Memoria nueva, sin dirección | `20261117_190922_zapatillas_peru.json` | — | 0,78 / 0,21 / 5,0 de 10 |
| C2. Memoria nueva, con dirección | `20261117_200040_zapatillas_peru_direccion.json` | — | 0,77 / 0,22 / 5,7 de 10 |

- Re-puntuar con etiquetas de audiencia: cargar los casos con `evaluacion.casos.cargar_nicho()` (ya aplica
  `zapatillas_peru.audiencia.yaml`) y recalcular VP/FP/VN/FN sobre `corridas[*].resultados[*].obtenido_publicar`.
- Hallazgo: 40 de 50 planes de dirección descartados en B eran más cortos que el mínimo (20 s). Decisión del
  operador: mínimo propio de la dirección = 15 s (el máximo no cambia).

### Tickets del S4

| Ticket | Tema | Estado |
|---|---|---|
| CLIP-32 | Umbral del juez | **Hecho** (commit d232ba5): `juez.umbral_fuerza: 3`, `prioridad` si fuerza ≥ 7, `python -m evaluacion.umbral` |
| CLIP-33 | Clips publicados → evaluación | **Hecho**: `evaluacion/etiquetar_audiencia.py` (link pegado > duración+fecha+título) y campo "Link del video ya publicado" en la revisión web (commit c72363e) |
| CLIP-34 | Medios como fuente (PoC) | **Hecho** con Magaly (`docs/calidad/MEDIOS_POC.md`): encuentra el momento que más rindió (fuerza 7, `medios_y_polemica`). Panorama: correr en la laptop (YouTube bloquea la nube) |

### Cierre del S5 y plan del S6 (histórico)

Abierto desde el S5: la cuenta de destino de los clips de medios (`docs/sprints/S5.md` §4: misma cuenta o
captación); mientras no se decida, misma cuenta del nicho. CLIP-35 y CLIP-36 ya están en Jira (Finalizada).

**S5 cerrado (2026-11-18):** CLIP-35, CLIP-27, CLIP-36 + fixes (umbral del juez, `fuente` en el plan, Secret del
notebook). 379 tests, CI en verde, PR Garyn14/clipeo#17 integrado. Demo con Latina Noticias: 2 clips aprobados.

**Transcripción: solo Colab** (decisión del operador; WhisperX local no se usa). Claude levanta el notebook en el
navegador integrado: celdas 1 y 2 → reiniciar sesión → celda 3 (reintentar si falla) → URL a `COLAB_TRANSCRIBE_URL`
de `D:\clipeo\.env`. Cuentas de Colab con los Secrets `HF_TOKEN` y `COLAB_AUTH_TOKEN`.

**S6 (aprobado por el operador el 2026-11-18): edición profesional (Q2 visual + Q4)**, empezando por un diagnóstico:
5 clips propios vs 5 top de otras cuentas (encuadre, subtítulos, ritmo, audio), base
`legacy/modulo_edicion_patrones_clipeo.md`. Candidatos además: el corte (FFmpeg local, 2 min 36 s para 2 clips) es
ahora el paso más lento; el transcriptor relee `legacy/.env` pero el `.env` real está en la raíz (arreglo de 1 línea).

**Hallazgo S5:** el umbral `juez.umbral_fuerza: 3` no se aplicaba en producción desde el S4 (bug del loader,
corregido). Desde el S5 llegan a la revisión más clips (todo lo de fuerza ≥ 3).

Hábito: publicar cada clip con su link pegado en la revisión; luego `etiquetar_audiencia --escribir`.

### Notas para operar en la laptop

- Panel: `CLIPEO_STREAM_DATA=/d/clipeo/stream_data python -m uvicorn app.main:app --reload --port 8000` (en
  `legacy/backend`) y `npm run dev` (en `legacy/frontend`) → http://localhost:5173.
- Los links pegados quedan en `legacy/investigacion/zapatillas_peru/publicados.jsonl` (subirlo al repo con git).
- YouTube bloquea descargas desde la nube: `medios_poc` y descargas de medios se corren en la laptop.

### Feedback de la demo (operador, 2026-11-17)

`demo_direccion` sobre la sesión `20261003_231807`: clip_c001_02 (Sorprende a Rafo) mejor (inicio y transición más
limpios; la música era de prueba y no se evalúa), clip_c001_03 (billetera) mejor, clip_c001_04 (pilla a Rafael)
"mucho mejor".

## Reglas del operador (no negociables)

- **TikTok: la cuenta tiene videos PRIVADOS propios del operador. NUNCA publicarlos, cambiarles la visibilidad,
  editarlos ni borrarlos** (2026-11-18). Al publicar, actuar solo sobre los borradores que envió Clipeo y que
  coinciden con un clip aprobado en la revisión; ante la duda, preguntar.
- Transcripción solo en Colab (`--colab`); WhisperX local no se usa.

## Pendientes del operador

- Borrar la rama `prueba/ci-bloqueo` en GitHub (PR #8 cerrado → "Delete branch").
- Al volver el repo a privado: la protección de `main` deja de aplicarse en el plan Free y Actions depende de la cuota de la cuenta.


- Configurar los Secrets `HF_TOKEN` y `AUTH_TOKEN` en Colab (ver `legacy/colab/README.md`).
- Entorno local (opcional, para demos): WSL + Docker Engine en la laptop; carpeta `D:\clipeo` en Remote Control
  (hoy figura "no disponible" para sesiones en la nube; alternativa: sesión local de Claude Code).

## Decisiones recientes

| Fecha | Decisión |
|---|---|
| 2026-12-10 | El pipeline usa un token de larga duración de Claude Code (CLIP-120) y avisa por correo si queda sin sesión. |
| 2026-12-10 | Aprendizaje Q5: nuestros clips publicados son la base y los externos, una muestra chica. Se agrega "picardía" (regateo y títulos con conflicto) para Fritz (CLIP-119). |
| 2026-12-10 | Migrar todo a AWS: **no por ahora** (CLIP-116). Sí al aviso de directos cada 30 min (CLIP-118). |
| 2026-12-10 | Las cuentas son del operador y de nicho (negocios en general, referencia @foresstclips). Fritz y Yolu son prospectos. |
| 2026-11-17 | Cierre S3: dirección editorial encendida por defecto (demo 3/3 mejor); memoria con datos de @nandoclips93; 10 casos etiquetados por audiencia; mínimo de 15 s para la dirección (máximo sin cambio). |
| 2026-11-17 | La verdad es la audiencia: con Fritz se explota la data existente; con clientes nuevos, hipótesis + refinamiento (épica Q6). El analista actúa como consultor. |
| 2026-11-17 | Revisión visual de @nandoclips93: 6/10 del top son recortes de TV/prensa (polémica) → backlog "medios como fuente" (CLIP-27). |
| 2026-11-17 | **Línea base:** detector cobertura 83%; juez precisión 0,94 y recall 0,25 (demasiado estricto). Prioridad sugerida: Q2 (edición) + calibrar el juez antes que Q3. |
| 2026-11-17 | **Riesgo aceptado:** repo público temporalmente para usar GitHub Actions gratis (la cuota del plan privado la consumió otro repo). Sin secretos en el historial (revisado); quedan visibles el email de commits, investigaciones sobre figuras públicas, docs de negocio y la memoria del nicho. Volver a privado más adelante. |
| 2026-11-17 | Foco del sistema: clips de calidad; infraestructura, nube, publicación y prospección pasan a secundario. |
| 2026-11-17 | `v1_full` es el piloto de referencia; se evoluciona (no se reescribe). Roadmap v0.3 con épicas Q1–Q5. |
| 2026-11-17 | Roles separados: analista (define/prioriza) y desarrollador (implementa tickets aprobados). |
| 2026-11-17 | Nube vs. local y automatización: decisión pendiente, épica secundaria CLIP-11. |
| 2026-11-16 | Gestión en Jira (`CLIP`), sprints semanales con demo revisada por el operador. |

## 2026-12-13: CLIP-129 creado

**CLIP-129** (Tarea, hija de la épica CLIP-125): analizar la calidad de imagen de los clips (quejas de "baja calidad"). En Por hacer.
