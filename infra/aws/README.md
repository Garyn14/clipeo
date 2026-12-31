# AWS de Clipeo · preparación (CLIP-109)

Publicación delegada (spike CLIP-87, opción E) en la **cuenta personal del operador, compartida con otro proyecto**.
Regla: **Clipeo no puede ver ni tocar nada que no sea suyo.** Claude no escribe llaves; usuarios y roles los crea
solo con OK explícito del operador. **Toda acción se anota en [`BITACORA.md`](BITACORA.md)** (el pase entre agentes).

## Cómo se aísla Clipeo

| Capa | Qué |
|---|---|
| Nombres | Todo recurso de Clipeo empieza con `clipeo-` (stack `clipeo-publicacion`, tabla, buckets, funciones, roles) y los parámetros van en `/clipeo/…`. |
| Región | Solo **`us-east-2` (Ohio)**: la organización de AWS a la que pertenece la cuenta (SCP) solo permite esa región, y la política de Clipeo niega cualquier otra. El otro proyecto (stack `dra-satipo-cuenta`) también está en Ohio: el aislamiento es por nombres y permisos, no por región. |
| Quién despliega | **Rol** IAM `clipeo-deployer` (sin llaves permanentes) con [`iam/clipeo-deployer.json`](iam/clipeo-deployer.json): solo recursos `clipeo-*`; no puede ver ni listar recursos ajenos, usuarios ni políticas. Confianza: [`iam/clipeo-deployer-trust.json`](iam/clipeo-deployer-trust.json) (solo esta cuenta). |
| Límite de permisos | Política **`clipeo-boundary`** ([`iam/clipeo-boundary.json`](iam/clipeo-boundary.json)): todo rol que cree el deployer **debe** llevarla como *permissions boundary*, así ninguna Lambda de Clipeo puede tocar el otro proyecto aunque se le adjunte una política más amplia. El deployer no puede quitar ni cambiar ese límite. |
| PC (operación diaria) | Credencial aparte `clipeo-pc` (se define en el diseño de CLIP-109): solo invocar las funciones `clipeo-*` y subir videos a su bucket. |
| Costo | Etiqueta `proyecto=clipeo` en todo. Presupuesto `clipeo-gasto` ([`presupuesto.json`](presupuesto.json)): filtra por servicio y tipo de uso, porque la etiqueta de costo solo la activa quien administra la organización. |
| Máquina (CLIP-174) | [`iam/clipeo-maquina.json`](iam/clipeo-maquina.json): solo una `t4g.small` con disco cifrado de hasta 30 GB, en una red propia. Cambiar o borrar, únicamente lo que tenga la etiqueta `proyecto=clipeo`, y esa etiqueta solo se puede poner al crear. Puede ver la lista de máquinas y redes de la cuenta, porque AWS no permite acotarlo. |
| Página (CLIP-174) | [`iam/clipeo-pagina.json`](iam/clipeo-pagina.json): cambiar y publicar solo la página con la etiqueta `proyecto=clipeo`. [`iam/clipeo-pagina-crear.json`](iam/clipeo-pagina-crear.json) es la versión amplia, que se activa **solo mientras se crea**: `cloudfront:CreateDistribution` no se puede limitar por etiqueta. |
| Perfil local | Todo comando usa `--profile clipeo`; el perfil `default` (otro proyecto) no se usa nunca. |

## Cómo quedó (2026-12-06)

- Cuenta en plan **Paid** (créditos ~US$99,76), miembro de una organización de AWS con SCP que solo permite `us-east-2`.
- Creados con el perfil del operador: políticas `clipeo-boundary` y `clipeo-deployer` (v2) y el rol `clipeo-deployer`,
  todos con la etiqueta `proyecto=clipeo`.
- Perfil local `clipeo` (en `~/.aws/config`, sin secretos): `role_arn` = rol `clipeo-deployer`,
  `source_profile = clipeo-admin`, región `us-east-2`.
- Aislamiento comprobado: con `--profile clipeo` se **niega** ver el stack del otro proyecto, listar usuarios IAM,
  listar parámetros SSM y grupos de logs.

## Uso

1. **Iniciar sesión** (el operador, en el navegador; dura unas horas):
   ```
   aws login --profile clipeo-admin
   ```
2. Claude trabaja solo con `--profile clipeo` (asume el rol limitado).
3. Pendiente para el primer despliegue: Billing → Cost allocation tags → activar `proyecto`; Budgets → crear
   `clipeo-mensual`, US$1, filtro etiqueta `proyecto=clipeo`.

Para cambiar una política: editar el JSON y publicar una versión nueva con el perfil del operador
(`aws iam create-policy-version --set-as-default`); el rol de Clipeo no puede cambiar sus propias políticas.
`clipeo-boundary` va en v2 (CLIP-109: `dynamodb:BatchGetItem`, `ssm:DeleteParameter`).

## Stack `clipeo-publicacion` (CLIP-109)

Diseño: [`docs/tickets/CLIP-109.md`](../../docs/tickets/CLIP-109.md). Código: `template.yaml` (SAM),
`funciones/clipeo_nube/` (`api.py`, `publicador.py`, `almacen.py`); los publicadores de Facebook, TikTok y YouTube
son los mismos de la PC (`legacy/backend/app/publicacion/*.py`), copiados al paquete por `empaquetar.py`.

**CLIP-110 (TikTok y YouTube).** Mientras una cuenta está en remoto, **su token es de AWS**: el publicador lo renueva
antes de publicar y lo guarda en `/clipeo/cuentas/<plataforma>/<nicho>` con el sello de la conexión (`conexion`); la
API solo acepta un token de la PC con un sello más nuevo (una reconexión). Los secretos de las apps están en
`/clipeo/apps/tiktok` y `/clipeo/apps/youtube` (SecureString; los copia la PC). Al volver a local, la acción
`devolver_cuenta` entrega el token vigente a la PC y lo borra. Si la Lambda se queda sin tiempo esperando la
confirmación, el encargo pasa a `verificando` y el Scheduler dispara `{"id", "modo": "verificar"}` cada 5 min (hasta 6
veces; nunca reenvía); después, `sin_confirmar` con correo.

**Desplegar** (con la sesión del operador vigente):
```
python infra/aws/empaquetar.py
cd infra/aws
sam deploy
```
`samconfig.toml` ya trae stack, región, perfil `clipeo`, bucket de artefactos `clipeo-sam-<cuenta>` y la etiqueta.
Desplegado por primera vez el 2026-12-06; prueba de humo real: encargar → subir → cancelar, y un disparo del
Scheduler que ejecutó `clipeo-publicador` (cuenta ficticia sin token → `devolver`, sin tocar Facebook).

## Alertas (CLIP-112)

- Tema SNS **`clipeo-alertas`**. `clipeo-publicador` avisa ahí cuando un encargo no sale bien (`error`,
  `sin_confirmar`, `devolver`, `reintentable`), con la plataforma, el cliente, el clip, el motivo y la hora en Lima,
  nunca con tokens. Además hay dos alarmas de CloudWatch que avisan al mismo tema:
  `clipeo-dlq-con-mensajes` (el Scheduler no pudo disparar) y `clipeo-publicador-errores` (la Lambda falló).
- **El correo no va en la plantilla** (no debe estar en el repo). Se suscribe una vez:
  `aws sns subscribe --profile clipeo --topic-arn <TemaAlertas> --protocol email --notification-endpoint <correo>`,
  y el operador confirma con el enlace que le llega. La suscripción sobrevive a los redespliegues.
- Con la PC prendida, Publicaciones muestra una alerta en las cuentas en remoto si `clipeo-dlq` tiene mensajes
  (acción `salud` de `clipeo-api`).
- Qué hacer con un mensaje en la DLQ: leerlo (`aws sqs receive-message --profile clipeo --queue-url <url>`). Trae
  el id del encargo. Ese encargo quedó `programado` sin salir; volver la cuenta a local y otra vez a remoto lo
  reencarga. Después, borrar el mensaje.

## Aviso de Claude Code sin sesión (CLIP-120)

- Si una llamada del pipeline a Claude Code falla por falta de sesión, la PC invoca `clipeo-api` con la acción
  **`alerta`** (`{"asunto", "texto"}`), que publica en `clipeo-alertas` (asunto ASCII ≤ 100, cuerpo ≤ 4000). Para eso
  `clipeo-api-rol` tiene `sns:Publish` sobre ese tema.
- Un aviso por episodio (la PC lo marca y la próxima llamada que funciona lo rearma). Detalle en
  `legacy/ai_client/alerta_sesion.py`.

## Aviso de directos (CLIP-118)

`clipeo-vigia` revisa cada **5 min** (parámetro `VigiaIntervalo` del template; 30 min hasta CLIP-156) si las cuentas activas de Directos están en vivo
(api-live de TikTok con `curl_cffi`, paquete propio `.build_vigia/`) y, cuando una **pasa** a estar en vivo, manda un
correo por `clipeo-alertas` para que el operador prenda la PC.

- **Objetivos:** el vigilante de la PC los manda en cada vuelta (acción `directos` de `clipeo-api` →
  `/clipeo/directos/objetivos`); ese envío es también el **latido**: si llegó hace menos de 7 min, la PC está prendida
  y su vigilante graba solo, así que la nube no avisa. `DIRECTOS_AVISO_NUBE=0` lo apaga en la PC (por defecto,
  encendido con `PUBLICACION_REMOTO=aws`).
- **Estado:** `/clipeo/directos/estado` (último resultado concluyente por cuenta): un correo por directo; un resultado
  no concluyente nunca cuenta como "terminó".
- **Costo:** 8.640 invocaciones de ~10 s × 256 MB al mes (≈ 22.000 GB-s) + ~27.000 llamadas de la PC a `clipeo-api`: dentro
  de la capa gratuita permanente de Lambda, Scheduler, SNS (correo) y SSM estándar.
- **Apagar sin borrar:** `aws scheduler update-schedule` del horario `clipeo/clipeo-vigia` con `--state DISABLED`.

## Grabación de directos en la nube (CLIP-156)

Con la PC apagada, `clipeo-vigia` lanza **`clipeo-grabador`**, que copia el FLV del directo de TikTok a
`s3://clipeo-videos-<cuenta>/directos/<captura>/`. Al prender la PC, el panel lo descarga, lo une y lo borra de S3.

- **Quién graba** (panel → Directos): *Automático* (la PC si manda su latido, cada 2 min; si no, la nube), *Solo PC* o
  *Solo nube*. Si la PC se prende a mitad de un directo que graba la nube, termina la nube. Una PC sin actualizar no
  manda configuración y entonces la nube **no** graba: solo avisa.
- **Partes:** una Lambda dura 15 min; antes de acabar lanza la siguiente y se solapan 12 s. Guarda un pedazo cada 2 min:
  si muere, se pierde como mucho ese pedazo, y el vigía retoma cuando vence el turno (4 min). `RecursiveLoop: Allow` es
  a propósito (AWS corta las cadenas de ~16 llamadas); la frenan los límites, `PARTES_MAX` y "Solo PC" (en ≤ 1 min).
- **Turno:** ítem `directo:<plataforma>:<usuario>` de `clipeo-encargos`. Impide grabar dos veces la misma cuenta.
- **Límites** (panel; por defecto 2 h al día y 20 h al mes por cuenta, 150 h y 80 GB al mes en total): ítems `cuota:...`,
  con el día de Lima. Al llegar, para y avisa por correo.
- **Unión** (`legacy/captura/unir_flv.py`): sin recodificar. Corta el solape por la hora de cada cuadro; si el streamer se
  reconecta, pega a continuación sin descartar nada. La copia de S3 se borra solo cuando la captura está completa en la
  PC y se comprobó su duración. Lo de la nube **no se procesa solo**: botón *Procesar* en Capturas recientes.
- **Costo:** 384 MB × 1 h = 1.350 GB-s; con el tope de 150 h, unos 202.500 GB-s al mes, la mitad de los 400.000 gratuitos
  (compartidos con el otro proyecto). S3 no es gratis siempre: ~US$0,023 por GB al mes mientras el video espera y unos
  centavos en operaciones; la descarga a la PC es gratis hasta 100 GB al mes (por eso el tope de 80 GB).
- **Apagar:** *Solo PC* en el panel, o `update-schedule` del vigía con `--state DISABLED`.
- **Orden al desplegar:** primero la PC con CLIP-156 (reiniciar `levantar`) y después `sam deploy`: el vigía nuevo espera un
  latido cada 2 min, y la versión anterior lo mandaba cada 10 (habría correos de más).

## Credencial de la PC (`clipeo-pc`)

La PC publica sola, así que necesita una llave permanente, con **un solo permiso**: invocar `clipeo-api`
([`iam/clipeo-pc.json`](iam/clipeo-pc.json)). Pasos (la llave la crea y guarda el operador, nunca en el chat):
1. IAM → Users → Create user `clipeo-pc`, **sin** acceso a la consola; Add permissions → Create inline policy →
   JSON con `iam/clipeo-pc.json`, nombre `clipeo-pc`. Etiqueta `proyecto=clipeo`.
2. Security credentials → Create access key → "Application running outside AWS".
3. En la PC: `aws configure --profile clipeo-pc` (región `us-east-2`).
4. En Clipeo, Configuración → avanzado: `PUBLICACION_REMOTO = aws` (`PUBLICACION_AWS_PERFIL` vacío = `clipeo-pc`)
   y reiniciar `levantar`.
Si la llave se filtrara: IAM → `clipeo-pc` → desactivarla. Solo permite encargar en cuentas que ya están en remoto.

## Dar de baja Clipeo

`sam delete --stack-name clipeo-publicacion --profile clipeo` borra solo lo de Clipeo (vaciar antes el bucket
`clipeo-videos-<cuenta>`; borrar a mano `clipeo-sam-<cuenta>` y los parámetros `/clipeo/cuentas/*`); luego el
operador elimina el rol `clipeo-deployer`, el usuario `clipeo-pc` y las dos políticas.
