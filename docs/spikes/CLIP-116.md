# Spike CLIP-116 · ¿Todo Clipeo en AWS a costo 0?

**Fecha:** 2026-12-10 · **Rol:** [Líder técnico] · **Estado:** para revisión del operador.
No se creó ningún recurso en AWS: el spike es solo lectura y documentación.

## Respuesta corta

**No se puede migrar todo a costo 0.** Tres piezas no caben en ninguna capa gratuita:

1. **La IA.** Hoy usa Claude Code con la suscripción del operador, que corre en su PC. En la nube habría que usar
   la API de Anthropic, que se paga por uso, y eso rompe la regla de "no gastar la API".
2. **La transcripción con GPU.** AWS no tiene GPU gratis; hoy es gratis gracias a Colab.
3. **La grabación de directos.** Graba sin parar durante horas, así que necesita un servidor encendido. Lambda corta a
   los 15 min y el servidor más barato (Lightsail) cuesta US$3,50–5 al mes.

**Sí caben en costo 0:**
- el panel web, en Amplify Basic;
- la base de datos;
- la publicación, que ya está en AWS;
- la vigilancia de directos, para saber cuándo empieza uno, aunque no para grabarlo.

**Recomendación:** **migración parcial, y no ahora.** Conviene un modelo **"nube como oficina, PC como taller"**: el
panel y el estado viven en AWS (se pueden ver y aprobar desde el celular aunque la PC esté apagada) y la PC sigue
procesando cuando está encendida. Hoy aporta poco frente a su costo en esfuerzo (L): la publicación, que era lo
crítico con la PC apagada, ya está en AWS (CLIP-108…113). Conviene retomarlo cuando el operador tenga clientes que
paguen o necesite operar fuera de casa.

## Volumen real de Clipeo (medido el 2026-12-10, últimos 30 días)

| Dato | Valor |
|---|---|
| Clips únicos producidos | 161 (≈ 5 al día) |
| Envíos a plataformas | 436 encolados, 239 enviados (tope 4 al día por cuenta) |
| Tamaño medio de un clip final | 16,8 MB → ≈ 2,7 GB al mes de clips |
| Sesiones procesadas | 35, con 21,5 GB (videos fuente, trozos, intermedios) |
| Directos grabados | 3 (0,2 GB) |
| Base de publicación (`data/`) | 1,8 MB |
| `stream_data/` acumulado | 111,9 GB (nunca se limpia) |

## Límites gratuitos vigentes (consultados el 2026-12-10)

| Servicio | Gratis | Duración | Fuente |
|---|---|---|---|
| **Amplify · plan Basic** | US$0. Hasta 25 apps, 2 backends, 5 vCPU-h de cómputo (builds incluidos), 400 GB-h de memoria, 100 GB de transferencia, 1 M de solicitudes y 1 GB de PostgreSQL por backend | **Mensual, sin vencimiento.** Al pasar el límite **se pausa** hasta el mes siguiente: "Amplify never bills you on Basic" | [amplify/pricing](https://aws.amazon.com/amplify/pricing/) |
| **"Always Free"** (30+ servicios) | Aplica también en el plan **Paid** (el de la cuenta) y a clientes existentes. Lo que pasa del límite consume créditos y después se cobra | Permanente | [free](https://aws.amazon.com/free/), [FAQ](https://aws.amazon.com/free/free-tier-faqs/) |
| Lambda | 1 M de invocaciones y 400.000 GB-s al mes *(cifra conocida; la página /free/ no la desglosa: confirmar en la consola)* | Permanente | idem |
| DynamoDB | 25 GB *(idem)* | Permanente | idem |
| Transferencia a internet | **100 GB al mes**, sumando todos los servicios | Permanente | [s3/pricing](https://aws.amazon.com/s3/pricing/) |
| Almacenamiento S3 | No es "always free" para cuentas nuevas. Cuesta ≈ US$0,023 por GB al mes *(referencia; confirmar para Ohio)* | — | [s3/pricing](https://aws.amazon.com/s3/pricing/) |
| Créditos de la cuenta | Quedan ≈ US$99,76 (plan Paid, ver `infra/aws/README.md`). **Vencen** a los 6 o 12 meses de abierta la cuenta: la FAQ se contradice | Temporal | [FAQ](https://aws.amazon.com/free/free-tier-faqs/) |
| Lightsail (servidor fijo) | Desde US$3,50 al mes (solo IPv6) o US$5 (IPv4). La página no dice cuántos meses gratis | — | [lightsail/pricing](https://aws.amazon.com/lightsail/pricing/) |

**Sobre "Amplify aumentó sus límites":** lo nuevo es el **plan Basic de US$0 con pausa en vez de cobro**, que es
justo lo que pide el criterio de costo 0. El antiguo "free tier de 12 meses" ya no aplica. Sus límites de cómputo,
5 vCPU-h al mes, sirven para un panel, no para procesar video.

> Los créditos no cuentan como costo 0: se acaban y vencen. El cálculo de abajo solo usa lo permanente.

## Matriz por componente

| Componente | Dónde corre hoy | Opción en AWS | Costo al mes | Esfuerzo | Riesgos |
|---|---|---|---|---|---|
| **Panel web** (React) | PC (`levantar`) | Amplify Basic (hosting) | **US$0** | S | Hay que exponerlo con login: el panel hoy no tiene autenticación |
| **API** (FastAPI) | PC | Lambda + URL de función, o backend Amplify | **US$0** (muy por debajo de 1 M de llamadas) | **L**: el backend asume archivos locales, procesos y SQLite | Reescribir partes del backend; tiempos de arranque |
| **Base de datos** (SQLite) | PC (`data/`, 1,8 MB) | DynamoDB (ya se usa en `clipeo-encargos`) o PostgreSQL de Amplify (1 GB) | **US$0** | M | Migrar el esquema y las consultas |
| **Publicación** | **Ya en AWS** (Lambda + DynamoDB + Scheduler) | Igual | ≈ US$0 (créditos hoy; dentro de "always free" por volumen) | — | Ya resuelto (CLIP-108…113) |
| **Clips finales** (para publicar) | PC → S3 (ya se suben) | S3 con borrado a los 30 días | ≈ **US$0,06** (2,7 GB) | S | No es 0 exacto, aunque es casi nada |
| **Videos fuente e intermedios** | PC (`stream_data/`, 21,5 GB al mes) | S3 | ≈ US$0,50 al mes si se borran a los 30 días; ≈ US$2,6 si se guarda todo | M | **No es costo 0.** Conviene dejarlos en la PC |
| **Descarga** (yt-dlp) | PC | Lambda | US$0 en cómputo | M | **Alto:** TikTok y YouTube suelen bloquear las IP de AWS. Los videos largos superan los 15 min de Lambda |
| **Transcripción** (Whisper con GPU) | **Colab gratis** | No hay GPU gratis en AWS. Whisper en CPU dentro de Lambda es lento y supera los límites | **> US$0** | — | Seguir con Colab |
| **IA** (agentes, juez, copy) | Claude Code con la suscripción del operador | Solo con la API de Anthropic o Bedrock: pago por uso | **> US$0** (rompe la regla de no gastar la API) | M | **Es el bloqueo principal** |
| **Corte y render** (FFmpeg) | PC | Lambda con una capa de FFmpeg: ≈ 161 clips × ~180 GB-s ≈ 29.000 GB-s, dentro de los 400.000 | **US$0** en cómputo | L | Depende de tener el video fuente en S3 (costo de arriba) y de la transferencia |
| **Vigilancia de directos** (¿empezó?) | PC (vigilante) | EventBridge Scheduler + Lambda cada pocos minutos | **US$0** | M | Mismo riesgo de bloqueo de IP |
| **Grabación de directos** | PC (yt-dlp continuo) | Lightsail o EC2 encendido | **≥ US$3,50** | M | No cabe en Lambda (dura horas) |
| **Navegador** (Colab, OAuth, perfiles) | Chrome CLIPEO del operador | No aplica | — | — | Sigue siendo del operador |

## Recomendación

1. **No migrar todo.** La IA y la GPU obligarían a pagar, y el pipeline completo es el corazón del producto: moverlo
   es esfuerzo L sin mejorar la calidad del clip, que es el foco.
2. **Si se quiere operar sin la PC encendida (más adelante)**, migración parcial en este orden, todo en costo 0:
   1. **Estado en la nube:** pasar la base de publicación y revisión a DynamoDB. La publicación ya la usa.
   2. **Panel en Amplify Basic con login,** de solo lectura y aprobación (revisar clips, aprobar o descartar), usable
      desde el celular.
   3. **Vigilancia de directos en Lambda,** que avisa por correo y deja el encargo para cuando la PC esté encendida.

   La PC (con Colab y Claude Code) sigue siendo el **taller** que produce los clips.
3. **Mientras tanto, una mejora barata y local:** limpiar `stream_data/` (112 GB acumulados), borrando o archivando
   los videos fuente procesados con más de 30 días. Se puede proponer como ticket aparte.

## Decisiones para el operador

- ¿Se archiva el spike (no migrar ahora) o se crean los tickets de la migración parcial (pasos 2.1 a 2.3)?
- ¿Ticket aparte para limpiar `stream_data/`?
