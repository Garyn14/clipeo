# Spike CLIP-87 · Publicar sin depender de la PC encendida

> [Líder técnico] · 2026-11-25 · Timebox: 1 día, sin código de producción. Decide el operador.
>
> **Actualización 2026-12-06:** se agrega la **opción E · publicación delegada** (propuesta del operador), que pasa a
> ser la recomendada. Las opciones A–D se conservan como antecedente. Ver la sección «E. Publicación delegada».
>
> **Ajuste 2026-12-06 (operador): migración progresiva, cuenta por cuenta.** No hay un interruptor global: cada
> cuenta (cliente × plataforma) elige quién la publica, `local` (por defecto, esta PC) o `remoto`. Lo local no se
> desactiva hasta que la nube esté 100 % probada; una cuenta vuelve a local con un clic. Aprobado: la opción E con
> este ajuste. Tickets CLIP-108…112; **CLIP-108 (etapa 1) integrado** en el PR #73.

## Pregunta

Hoy la cola de publicación (TikTok en borrador, YouTube Shorts) corre en un hilo del backend local
(`backend/app/publicacion/motor.py`): si la PC está apagada a las 8/12/16/20, ese horario se pierde. ¿Se puede sacar
**solo la publicación** a un servicio siempre encendido, con **costo ≈ 0**, sin perder lo que ya garantiza el motor
(no reenviar a ciegas, `publish_id` guardado antes de subir, eventos por llamada, horarios predecibles)?

## Qué tiene que viajar

| Pieza | Hoy | Tamaño / ritmo | Comentario |
|---|---|---|---|
| Cola y eventos | SQLite `data/publicacion.db` | KB | El motor ya es casi independiente del resto (solo lee el video y el texto del clip). |
| Videos aprobados | `stream_data/<sesión>/clips/*.mp4` | 15–40 MB c/u; ~12/día por cliente y plataforma | Es lo único pesado. Con 2 clientes × 2 plataformas: **~20 GB/mes de salida**. |
| Tokens OAuth | `publicacion.db` (TikTok y YouTube) | KB | Secretos: viajan cifrados en tránsito y quedan solo en el servidor. |
| Credenciales de las apps | `.env` (`TIKTOK_CLIENT_*`, `YOUTUBE_CLIENT_*`) | KB | Igual que hoy, pero en el `.env` del servidor. |
| Callback OAuth de YouTube | `http://localhost:8000/...` | — | Pasa a una URL https del servidor (hay que registrarla en Google Cloud). TikTok ya funciona pegando la URL de vuelta. |

Lo que **no** viaja: descarga, transcripción (Colab), agentes (Claude Code de la PC), revisión de clips y directos.
Siguen en la PC; solo se desacopla el último paso.

## Opciones con costo ≈ 0

### A. VM gratuita siempre encendida (Oracle Cloud Always Free) — *recomendada el 2026-11-25, superada por E*

El motor de publicación se empaqueta como un servicio propio (`publicador/`, mismo código y misma base) en una VM
gratuita con Docker. El panel local, al aprobar un clip, **sube el video y su texto** al servicio; la página
Publicaciones lee el estado del servicio en vez de la base local.

- **A favor:** reutiliza el motor tal cual (horarios, reintentos, eventos, recuperación); sin reescritura serverless.
  Oracle incluye mucha salida gratis (lo que pesa aquí son los ~20 GB/mes de videos), disco en bloque y una VM Arm
  suficiente para este trabajo.
- **En contra:** alta de cuenta con tarjeta (verificación, sin cargo); Oracle **recortó en 2026** la asignación de
  las VM Ampere A1 (reportes de 4→2 OCPU y 24→12 GB, con fechas y alcance contradictorios) y puede **reclamar
  instancias ociosas**; hay que mantener la VM (actualizaciones, respaldos de la base) y exponer https (Cloudflare
  Tunnel gratuito o Caddy con un dominio gratuito).

### B. Serverless: contenedor con tarea programada (Google Cloud Run + Cloud Scheduler) y almacenamiento de objetos

- **A favor:** sin servidor que mantener; la capa gratuita de Cloud Run sobra para 4 ejecuciones cortas por hora.
- **En contra:** el motor actual asume un proceso vivo y SQLite local; habría que **reescribirlo sin estado** (base
  gestionada o archivo en almacenamiento de objetos con bloqueo). La salida de video desde Google Cloud **no es
  gratuita** fuera de un margen chico, así que los videos irían en Cloudflare R2 (10 GB gratis, salida gratis):
  dos proveedores, más piezas.

### C. GitHub Actions con cron

- **En contra (descartada):** el repositorio es **público** (logs visibles); los cron de Actions llegan con **5–30
  min de retraso y a veces se saltan**, inaceptable para horarios fijos; GitHub puede desactivar los cron en repos
  inactivos. Igual haría falta R2 para los videos.

### D. VPS de pago mínimo (~US$4–6/mes)

- **A favor:** lo más simple y estable (sin recortes ni reclamos de instancias ociosas).
- **En contra:** rompe "costo ≈ 0 hasta tener ingresos". Queda como plan B si Oracle falla.

## Comparación

| | A. VM gratuita | B. Serverless + R2 | C. Actions | D. VPS pago |
|---|---|---|---|---|
| Costo | 0 (con riesgo de recortes) | 0 dentro de cuotas | 0 | ~US$5/mes |
| Reescritura del motor | Mínima (empaquetar + API de sincronía) | Grande (sin estado) | Grande | Mínima |
| Horarios a tiempo | Sí | Sí | **No** | Sí |
| Mantenimiento | VM + respaldos | Bajo | Bajo | VM + respaldos |
| Riesgo principal | Política de Oracle | Más piezas y proveedores | Retrasos, repo público | Costo |

## Recomendación del 2026-11-25 (superada por la opción E)

**Opción A** (Oracle Always Free), con la **D** como plan B usando exactamente el mismo contenedor. El código no
cambia entre A y D: solo dónde corre. Antes de implementar, el operador debe confirmar en la página oficial de Oracle
la asignación vigente y la política de instancias ociosas, y crear la cuenta (Claude no crea cuentas ni escribe
credenciales).

**Sin cambiar todavía:** directos, transcripción y agentes siguen en la PC. Un directo solo se graba con la PC
encendida (desde una IP de centro de datos el bloqueo de TikTok sería peor), y Claude Code se usa con la sesión del
operador en su máquina.

## Borrador de tickets (si se aprueba)

1. **Publicador como servicio:** extraer `backend/app/publicacion/` a un paquete `publicador/` con su propio
   FastAPI, Dockerfile y la misma base; el backend local lo usa como hoy (sin cambios visibles). Tests en verde.
2. **Sincronía PC → servicio:** al aprobar un clip, subir video + texto al servicio (con reintento y verificación de
   hash); la página Publicaciones lee el estado remoto; modo `PUBLICADOR_URL` vacío = local como hoy.
3. **Despliegue:** VM + Docker + https (Cloudflare Tunnel), `.env` del servidor, respaldo diario de la base,
   redirect URI de YouTube nueva. Guía en `docs/OPERACION.md`.
4. **Corte y prueba:** migrar las cuentas conectadas (o reconectarlas), una semana en paralelo solo con TikTok
   borradores y luego YouTube.

---

## E. Publicación delegada (AWS serverless) — **recomendada (2026-12-06)**

### Idea

No se muda el motor: **solo se delega el último paso**. La PC sigue siendo la que decide (cola, horarios, tope
diario, separación de 2 h, regla nocturna, revisión) y un servicio remoto **solo ejecuta** "publica X en la cuenta Y a
tal hora". No hay nada siempre encendido: cada encargo programa un disparo único que enciende una función, publica,
guarda el resultado y se apaga.

**La hora se calcula en local.** La estimación que ya muestra la página Publicaciones (`horarios.estimar`) pasa a ser
la hora del encargo. Funciona porque **el plan solo cambia por acciones del operador en la PC** (reordenar,
descartar, pausar, cambiar horarios o tope): con la PC apagada nadie cambia nada y lo encargado sigue siendo válido.
Cuando algo cambia con la PC prendida, local recalcula y **actualiza** los encargos afectados (idempotente por id).
Las reglas de horarios viven en un solo lugar; no se duplican en el remoto.

### Flujo

```
PC (modo remoto)                         AWS
────────────────                         ───────────────────────────────────────
cola local ──encarga / actualiza──►  API (Lambda) ──► DynamoDB: encargos
   │        (video directo a S3 con     └──► EventBridge Scheduler: un disparo por encargo
   │         URL firmada)                              │ a la hora exacta
   │                                                   ▼
   ◄──── consulta resultados ───────────  Lambda publicador ──► TikTok / YouTube / Facebook
                                          (lee el video de S3 y la conexión cifrada,
                                           publica, guarda el resultado, se apaga)
```

1. **Interruptor** `PUBLICACION_MODO=local|remoto` (Configuración). En `local` el motor publica como hoy.
2. En `remoto`, todo lo que entra a la cola local se **encarga** automáticamente: el estado local pasa a
   **`encargada`** (el "flag de enviado") y guarda el id y la versión del encargo.
3. El **sincronizador** local (reemplaza al envío en modo remoto) encarga lo nuevo, actualiza lo que cambió de hora,
   cancela lo descartado o pausado y **trae resultados**: `encargada` → `en_bandeja` / `publicada` / `error` /
   `sin_confirmar`, con la etiqueta "(remoto)".
4. Volver a local es **solo configuración**: se cancelan los encargos pendientes, vuelven a la cola local y las
   conexiones regresan (ver decisión 1).

### Piezas y buenas prácticas

| Pieza | Para qué | Práctica |
|---|---|---|
| **S3** | Videos encargados | Subida directa desde la PC con URL firmada; regla de ciclo de vida que borra a los N días de publicado. |
| **DynamoDB** | Un registro por encargo (estado, hora, `publish_id`, resultado, versión) | Transiciones **condicionales** (`programado → enviando`): un disparo doble no puede publicar dos veces. Modo aprovisionado bajo (el gratis siempre no cubre bajo demanda). |
| **EventBridge Scheduler** | Disparo único por encargo, `ActionAfterCompletion=DELETE` | Sin reintentos ciegos (0 reintentos); fallos a una cola de mensajes fallidos (DLQ). |
| **Lambda publicador** | Reutiliza los publicadores Python actuales | Guarda el `publish_id` **antes** de subir; si queda dudoso → `sin_confirmar` y programa su propia verificación. |
| **Lambda API** | Encargar, actualizar, cancelar, consultar resultados | Contrato versionado; autenticación IAM con un usuario de permisos mínimos para la PC. |
| **Parameter Store (SecureString)** | Conexiones OAuth por cuenta | Cifrado con la clave gestionada `aws/ssm`; gratis a diferencia de Secrets Manager. |
| **AWS SAM** | Infraestructura como código en el repo | Se crea y destruye con un comando; permisos mínimos por pieza; **alarma de presupuesto US$1**. |

### Decisiones no negociables

1. **Las conexiones tienen un solo dueño.** TikTok y YouTube rotan sus permisos al renovarse: si la PC y el remoto
   renovaran a la vez, uno invalidaría al otro. En modo remoto **el remoto es el dueño**; al volver a local se
   traen de vuelta. Facebook (permisos de página que no vencen) no tiene este problema.
2. **Lo encargado no se mueve a ciegas:** cada cambio es una actualización versionada; si la versión no cuadra, se
   cancela y se vuelve a encargar.
3. **Nunca reenviar a ciegas** (igual que hoy): lo dudoso queda `sin_confirmar` para revisión.
4. **Escala por datos, no por arquitectura:** más clientes o cuentas = más registros y más disparos.

### Costo (verificado el 2026-12-06 en fuentes oficiales; reconfirmar al crear la cuenta)

Volumen estimado: 3 clientes × 3 plataformas × tope 5/día ≈ **1 350 publicaciones/mes**, ~25 MB c/u.

| Servicio | Gratis siempre (no vence a los 12 meses) | Uso estimado | Costo |
|---|---|---|---|
| Lambda | 1 M solicitudes y 400 000 GB-s al mes | ~1 350 ejecuciones × ~30 GB-s ≈ 40 000 GB-s | 0 |
| EventBridge Scheduler | 14 M invocaciones al mes | ~1 400 | 0 |
| DynamoDB | 25 GB y 25 RCU/WCU aprovisionadas | KB | 0 |
| Salida a internet | **100 GB/mes** agregados en toda la cuenta | ~34 GB | 0 |
| Parameter Store estándar | Sin cargo; KMS con 20 000 solicitudes gratis al mes (dato de terceros, confirmar) | Pocas | 0 |
| S3 | No es gratis siempre | Pocos GB transitorios por el borrado automático | centavos |

**Ojo con la cuenta:** desde el 15-07-2025 las cuentas nuevas eligen *plan Gratis* o *plan de Pago* (ambos con
US$100 de crédito + hasta US$100 más). El **plan Gratis cierra la cuenta al terminar** (90 días para pasar a pago o
se borra). Recomendación: crear la cuenta en **plan de Pago** (los créditos y lo gratis siempre siguen aplicando) con
la alarma de presupuesto de US$1. Si el operador ya tuvo una cuenta AWS, no recibe créditos, pero lo gratis siempre
sí aplica.

### Alternativas fuera de AWS (mismo contrato, otra implementación)

| Opción | Por qué no es la primera |
|---|---|
| Google Cloud (Cloud Run + Cloud Tasks + Firestore + Cloud Storage) | Equivalente directo y Python, pero la salida a internet gratis es mínima (no verificado a fondo): unos dólares al mes. Plan alternativo válido. |
| Cloudflare (Workers + Durable Objects + R2) | R2 sin costo de salida, pero **no corre nuestro Python** (reescribir publicadores) y el plan gratis limita la CPU. |
| Equipo propio en casa (Raspberry Pi / mini PC) | Cero nube y mismo código; compra única y depende de la luz e internet de casa. **Plan B.** |
| Opciones A–D de arriba | Algo siempre encendido que mantener; Oracle recortó y reclama instancias. |

Como el contrato (encargar / actualizar / cancelar / resultados) es el mismo, se puede cambiar de proveedor **sin
tocar lo local**.

### Riesgos

- **Traspaso de conexiones** (decisión 1): es el punto delicado; por eso Facebook va primero.
- **Plataformas que rechacen IP de centro de datos** al publicar: se detecta en la etapa 2 con un solo cliente.
- **PC apagada más tiempo que lo encargado:** no aplica, porque en modo remoto todo lo encolado se encarga.
- **Conexión que vence con la PC apagada** (p. ej. reautorizar TikTok): el remoto marca error y se avisa; requiere
  al operador igual que hoy.

### Etapas (cada una con demo; nada se integra sin OK del operador)

0. **Decisión (este documento).** El operador crea la cuenta de AWS (plan de Pago, alarma US$1). Claude no crea
   cuentas ni escribe credenciales. *Demo:* spike aprobado y cuenta lista.
1. **Preparar lo local, sin nube.** Interruptor de modo, estado `encargada`, sincronizador y un **remoto simulado**
   en proceso para probar. *Demo:* en modo local nada cambia; en modo simulado los clips pasan a `encargada` →
   "publicada (remoto)".
2. **Primer remoto real: solo Facebook y un cliente.** Infraestructura SAM (S3, DynamoDB, API, Scheduler, Lambda
   publicador). *Demo:* con la PC apagada, un Reel sale a su hora y al prenderla figura "publicado (remoto)".
3. **TikTok y YouTube.** Traspaso de conexiones con dueño único y vuelta a local sin código. *Demo:* un cliente
   completo en las 3 plataformas con la PC apagada, y regreso a local.
4. **Operación y corte.** Alertas de error, verificación de `sin_confirmar` en el remoto, guía en
   `docs/OPERACION.md`; una semana en paralelo y luego los 3 clientes. *Demo:* una semana sin depender de la PC.

**Con el ajuste de migración progresiva**, cada etapa se aplica **cuenta por cuenta**: el "modo" de la etapa 1 es por
cuenta (`cuentas.ejecucion`), la etapa 2 pasa a remoto una sola cuenta de Facebook, y el corte de la etapa 4 avanza
cuenta por cuenta, siempre con regreso a local disponible.

### Tickets (creados en Jira el 2026-12-06)

| Ticket | Etapa | Qué | Estado |
|---|---|---|---|
| CLIP-108 | 1 | Modo por cuenta (`local`/`remoto`), estado `encargada`, sincronizador (`delegada.py`), contrato `remoto.py` y remoto simulado; tests. | **Finalizada** (PR #73) |
| CLIP-109 | 2 | Infraestructura AWS con SAM (S3, DynamoDB, API, Scheduler, Lambda publicador de Facebook), permisos mínimos, alarma de presupuesto. En la cuenta del operador, aislada del otro proyecto (`infra/aws/README.md`). | En revisión (PR #75, desplegado) |
| CLIP-110 | 3 | Conexiones con dueño único (traspaso PC ↔ remoto) y TikTok/YouTube remotos. | Por hacer |
| CLIP-111 | 3 | Volver a local sin código: cancelar encargos pendientes en el remoto real y devolverlos a la cola. | Por hacer |
| CLIP-112 | 4 | Operación: alertas, verificación de `sin_confirmar`, `docs/OPERACION.md` y corte cuenta por cuenta. | Por hacer |

**Lo que dejó la etapa 1 (CLIP-108)** y usan las siguientes:
- La PC decide la hora (`horarios.estimar`) y encarga con `encargar(id, versión, hora…)`; cada revisión cancela lo
  sobrante → trae resultados → encarga lo nuevo y reprograma lo que cambió. Lo que sale en menos de 10 min queda firme.
- Nunca duplicar: el id del encargo se anota antes de pedirlo (`remoto_pendiente`), un reintento usa el mismo id,
  la PC no envía nada con `remoto_pendiente`, y un resultado remoto se aplica aunque el clip figure cancelado.
- `PUBLICACION_REMOTO` elige el ejecutor (vacío = ninguno, `simulado`); CLIP-109 agrega el de AWS con el mismo contrato.
- Volver a local ya funciona con el simulado; CLIP-111 lo lleva al remoto real.

## Fuentes de la opción E (consultadas el 2026-12-06)

- AWS Free Tier: [preguntas frecuentes](https://aws.amazon.com/free/faqs/),
  [actualización de 2025 (créditos y planes)](https://aws.amazon.com/blogs/aws/aws-free-tier-update-new-customers-can-get-started-and-explore-aws-with-up-to-200-in-credits/).
- Salida de datos: [100 GB/mes gratis](https://aws.amazon.com/blogs/aws/aws-free-tier-data-transfer-expansion-100-gb-from-regions-and-1-tb-from-amazon-cloudfront-per-month/),
  [preguntas frecuentes de la red global](https://aws.amazon.com/about-aws/global-infrastructure/global-network/faqs).
- EventBridge Scheduler: [precios](https://aws.amazon.com/eventbridge/pricing/),
  [borrado tras completar](https://aws.amazon.com/blogs/compute/automatically-delete-schedules-upon-completion-with-amazon-eventbridge-scheduler).
- Parameter Store: [cifrado con KMS](https://docs.aws.amazon.com/kms/latest/developerguide/services-parameter-store.html),
  [Parameter Store vs Secrets Manager](https://builder.aws.com/content/3Kle9C6B3xeZc2B4BHEnQCGqHOy/parameter-store-vs-secrets-manager-when-dollar040-is-worth-it).

## Fuentes (consultadas el 2026-11-25; reconfirmar antes de implementar)

- Oracle Always Free: [documentación oficial](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm),
  [recorte de A1 en 2026 (Linuxiac)](https://linuxiac.com/oracle-quietly-cuts-free-tier-ampere-a1-resources-in-half/),
  [InfoQ](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/),
  [desglose de la capa gratuita](https://fullmetalbrackets.com/blog/oci-free-tier-breakdown).
- Cloudflare R2: [precios](https://developers.cloudflare.com/r2/pricing/).
- Cloud Run: [precios](https://cloud.google.com/run/pricing).
- GitHub Actions: [límites](https://docs.github.com/en/actions/reference/limits),
  [retrasos de los cron](https://github.com/orgs/community/discussions/185355).
