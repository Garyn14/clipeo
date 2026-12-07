# Bitácora de acciones en AWS (Clipeo)

> **Regla del operador (2026-12-07):** cada acción sobre AWS se anota aquí **en el momento**. La conversación puede
> pasar a otro agente en cualquier momento, y este archivo es el "pase". Se anotan: fecha, quién la hizo, con qué
> perfil, qué cambió y cómo se revierte. **Nunca** se anotan llaves, tokens ni contraseñas.
>
> Cuenta `316658061957` (Paid). Es miembro de la organización `738370936078`, que es del operador (confirmado el
> 2026-12-07). Solo se usa la región `us-east-2`, la única que permite el SCP.
> La cuenta tiene **otro proyecto** (stack `dra-satipo-cuenta`, perfil local `default`): **no se toca**.
> Reglas: `infra/aws/README.md`. Estado general: `docs/ESTADO.md`.

## Estado actual (actualizar con cada acción)

| Recurso | Estado |
|---|---|
| Políticas IAM | `clipeo-boundary` **v3**, `clipeo-deployer` **v3** (CLIP-112: SNS y alarmas `clipeo-*`) |
| Rol `clipeo-deployer` | Activo. Lo asume el perfil local `clipeo`. |
| Stack `clipeo-publicacion` | Desplegado: Lambdas `clipeo-api` y `clipeo-publicador`, tabla `clipeo-encargos`, bucket `clipeo-videos-316658061957`, grupo de Scheduler `clipeo`, cola `clipeo-dlq`, tema SNS `clipeo-alertas` y alarmas `clipeo-dlq-con-mensajes` y `clipeo-publicador-errores` (CLIP-112), roles `clipeo-api-rol`, `clipeo-publicador-rol` y `clipeo-scheduler-rol`. |
| Bucket `clipeo-sam-316658061957` | Artefactos de SAM (privado). |
| Parámetros SSM `/clipeo/cuentas/*` | Tokens de Página (SecureString), desde el 2026-12-07: `/clipeo/cuentas/facebook/tio_yolu` (NandoClips-yol), `/clipeo/cuentas/facebook/franco_vidal` (Nandofranclips) y `/clipeo/cuentas/facebook/zapatillas_peru` (NandoClips-zpt). |
| Usuario IAM `clipeo-pc` | **Creado** (opción A, usuario simple, elegida por el operador). Política en línea `clipeo-pc` = `iam/clipeo-pc.json` (solo `lambda:InvokeFunction` sobre `clipeo-api`). Sin acceso a la consola. **1 llave**, creada por el operador el 2026-12-07 y guardada solo en el perfil local `clipeo-pc`. |
| Cuentas de Clipeo en remoto | **Las 3 de Facebook**, desde el 2026-12-07: Tío Yolu (NandoClips-yol, id 9, demo de CLIP-109), Franco Vidal (Nandofranclips, id 8) y Fritz (NandoClips-zpt, id 7). Las 6 de TikTok y YouTube publican desde la PC (CLIP-110). Para volver: Publicaciones → "Volver a esta PC" o `POST /publicaciones/cuentas/<id>/ejecucion {"ejecucion":"local"}`. |
| Suscripción a `clipeo-alertas` | Correo del operador (no se anota aquí), creada el 2026-12-07 09:07 y **confirmada** por el operador (09:09). |
| Presupuesto `clipeo-mensual` | **Descartado (2026-12-07).** La cuenta está en un "proyecto" de la organización con **límite de gasto mensual de US$20** (cubre también al otro proyecto), y la etiqueta de costos solo la puede activar quien administra la organización. Si el operador ve un gasto raro, pide revisarlo: Claude lo consulta por servicio con `aws ce get-cost-and-usage --profile clipeo --region us-east-1` (solo lectura). |
| Config local | `PUBLICACION_REMOTO = aws` (desde el 2026-12-07; vuelve a vacío para apagar el modo remoto). `PUBLICACION_AWS_PERFIL` vacío = `clipeo-pc`. Código al día con el PR #80 (`levantar` reiniciado el 2026-12-07 08:17). |

## Perfiles locales de AWS CLI (en `~/.aws/config`, sin secretos en el repo)

| Perfil | Qué es | Quién lo usa |
|---|---|---|
| `default` | Del **otro proyecto** | Nadie de Clipeo. |
| `clipeo-admin` | Sesión temporal del operador (`aws login --profile clipeo-admin`; vence en horas). | Claude, solo para cambios en IAM de Clipeo y con OK del operador. |
| `clipeo` | Asume el rol `clipeo-deployer` desde `clipeo-admin`. Región `us-east-2`. | Claude: todo despliegue y lectura. |
| `clipeo-pc` | Llave del usuario `clipeo-pc`, guardada por el operador (`aws configure`). Región `us-east-2`. | El backend (`PUBLICACION_AWS_PERFIL` vacío = `clipeo-pc`). |

## Registro

| Fecha | Quién | Perfil | Acción | Cómo revertir |
|---|---|---|---|---|
| 2026-12-06 | Operador | — | Instaló AWS CLI 2.43.3 y SAM CLI 1.174.1 con `winget`. | `winget uninstall` |
| 2026-12-06 | Operador | — | `aws login --profile clipeo-admin`: creó el perfil local `clipeo-admin`. | Borrar la sección del perfil en `~/.aws/config`. |
| 2026-12-06 | Claude | `clipeo-admin` | **Revisión de solo lectura**: identidad, plan Paid (US$99,76 de créditos), sin recursos `clipeo-*` previos. Encontró la organización y el SCP (`us-east-1`, `us-west-1`, `us-west-2` y `sa-east-1` bloqueadas) y el stack `dra-satipo-cuenta` en `us-east-2`. | — |
| 2026-12-06 | Claude (OK del operador: "Sí, créalos") | `clipeo-admin` | Creó las políticas `clipeo-boundary` y `clipeo-deployer` y el rol `clipeo-deployer` (con `clipeo-deployer-trust.json`, la política adjunta y la etiqueta `proyecto=clipeo`). | `aws iam detach-role-policy` + `delete-role` + `delete-policy` |
| 2026-12-06 | Claude | local | Configuró el perfil `clipeo`: `role_arn` del rol `clipeo-deployer`, `source_profile=clipeo-admin`, `us-east-2`, `role_session_name=clipeo-claude`. | Borrar el perfil en `~/.aws/config`. |
| 2026-12-06 | Claude | `clipeo` | Probó el aislamiento: le niega ver el stack ajeno y listar usuarios. Vio que el perfil podía listar los **nombres** de los parámetros SSM y de los grupos de logs de toda la cuenta. | — |
| 2026-12-06 | Claude | `clipeo-admin` | `clipeo-deployer` **v2**: le quitó `ssm:DescribeParameters` y `logs:DescribeLogGroups`. Volvió a probar y ahora ambos se niegan. | `create-policy-version` con el JSON anterior |
| 2026-12-06 | Claude (OK del operador: "Aprobado, procede") | `clipeo-admin` | `clipeo-boundary` **v2**: agregó `dynamodb:BatchGetItem` y `ssm:DeleteParameter`. | `create-policy-version` / `set-default-policy-version v1` |
| 2026-12-06 | Claude | `clipeo` | Creó el bucket `clipeo-sam-316658061957`: privado, con bloqueo de acceso público y la etiqueta. | `aws s3 rb --force` |
| 2026-12-06 | Claude | `clipeo` | `sam deploy`: creó el stack `clipeo-publicacion`. | `sam delete --stack-name clipeo-publicacion` (vaciar antes el bucket de videos) |
| 2026-12-06 | Claude | `clipeo` | Redespliegue: la URL firmada de S3 pasó al endpoint regional (con el global daba 403). | — |
| 2026-12-06 | Claude | `clipeo` | Prueba de humo real (`infra/aws/humo.py`, cuenta ficticia `prueba_humo`): encargar, subir, cancelar y un disparo real del Scheduler. Terminó en `devolver` y no tocó Facebook. Después borró los ítems `humo-*` de la tabla y los videos. La DLQ quedó vacía. | — |
| 2026-12-06 | Claude | local | Instaló en la PC `boto3`, `moto` (tests) y `botocore[crt]` (necesario para usar `aws login` desde Python). | `pip uninstall` |
| 2026-12-07 | Operador | — | Integró el PR #75 (CLIP-109) en `main`. Confirmó que la organización de AWS es suya. | — |
| 2026-12-07 | Operador | — | Para el acceso de la PC eligió la **opción A** (usuario simple) frente a B (usuario + rol) y C (Roles Anywhere). B y C quedan como mejora futura. | — |
| 2026-12-07 | Claude (OK del operador: "Sigamos el plan original") | `clipeo-admin` | Creó el usuario IAM `clipeo-pc` con la etiqueta `proyecto=clipeo` y la política en línea `clipeo-pc` (`iam/clipeo-pc.json`). No tiene llaves ni acceso a la consola. Nota: el SCP de la organización **niega** `iam:GetLoginProfile`, así que no se puede comprobar el acceso a la consola por CLI; no se creó ningún perfil de inicio de sesión. | `aws iam delete-user-policy --user-name clipeo-pc --policy-name clipeo-pc` + `aws iam delete-user --user-name clipeo-pc` (antes, borrar sus llaves) |
| 2026-12-07 | Operador | — | Creó la llave del usuario `clipeo-pc` en la consola y la guardó con `aws configure --profile clipeo-pc`. | IAM → `clipeo-pc` → desactivar o borrar la llave |
| 2026-12-07 | Claude | `clipeo-pc` | Comprobó la llave (sin leerla): la identidad es `user/clipeo-pc`; invocar `clipeo-api` (`consultar` vacío) responde ok; listar stacks se niega, como corresponde. | — |
| 2026-12-07 | Claude | local | Puso `PUBLICACION_REMOTO = aws` desde la API de Configuración (`PUT /config/env`). Mientras ninguna cuenta esté en remoto, no cambia nada. | Configuración → `PUBLICACION_REMOTO` vacío |
| 2026-12-07 | Claude | `clipeo` | Redespliegue: la regla de ciclo de vida del bucket de videos pasó de **7 a 30 días**. Motivo: la cola de Tío Yolu en Facebook (39 clips, unos 633 MB) llega hasta el 2026-12-14, y con 7 días se habrían borrado videos antes de publicarse. Rama `clip-109-ciclo-videos`. | Volver a 7 en `template.yaml` y `sam deploy` |
| 2026-12-07 | Claude (OK del operador: "Adelante" con la demo) | local + `clipeo-pc` | Pasó **Facebook · Tío Yolu (id 9)** a remoto con `POST /publicaciones/cuentas/9/ejecucion`. El token de la Página se copió a SSM (`/clipeo/cuentas/facebook/tio_yolu`). En la siguiente revisión del motor se suben sus 39 videos y se encargan con su hora. | "Volver a esta PC": cancela lo encargado y lo devuelve a la cola local. Si no queda nada en curso, también borra el token de SSM. |
| 2026-12-07 00:48 | Claude | local | **Corte de la noche:** el operador apaga la PC con el encargo a medias (15 de 39 encargados; el resto sigue 'En cola'). El primer Reel remoto (`clip_c001_08`) está programado para las 00:50 Lima. **Al día siguiente (próximo agente):** con la PC prendida y el `levantar` corriendo, el motor trae los resultados de lo ya publicado y encarga lo que falta. Hay que verificar en Publicaciones (Facebook · Tío Yolu) que lo de la noche figure 'Publicado (remoto)' (o revisar `clipeo-encargos` con `--profile clipeo`), que ya no quede nada 'En cola' y que la DLQ `clipeo-dlq` esté vacía. Después, demo con el operador y CLIP-109 → Finalizada. | — |
| 2026-12-07 06:51 | Claude | `clipeo` (lectura) | **Resultado de la noche (PC apagada):** AWS publicó **4 Reels** de Tío Yolu a su hora: 00:50 (`clip_c001_08`, FB `1701895494826229`), 02:50 (`clip_c002_01`, `1026402843188983`), 04:50 (`clip_c002_02`, `1660113648748108`) y 06:50 (`clip_c002_04`, `1634623331134803`). Al prender la PC, los tres primeros ya figuran `en_bandeja` en la cola local y el de las 06:50 se concilia en la siguiente revisión. La DLQ está vacía y no hay encargos en AWS sin su publicación local. El encargo que se cortó a medias (pub 407) quedó reservado y no llegó a AWS; el motor lo reintenta con el mismo id. El motor siguió subiendo lo que estaba 'En cola'. Script de conciliación de solo lectura: `infra/aws/conciliar.py`. | — |
| 2026-12-07 | Operador | — | **Demo OK** de CLIP-109: vio los Reels publicados desde AWS en la Página NandoClips-yol. CLIP-109 pasa a **Finalizada** en Jira. | — |
| 2026-12-07 | Operador | — | Integró los PR #79 (videos 30 días) y #80 (encargos nuevos con presupuesto de 120 s por revisión: la subida de videos ya no frena al motor) y reinició `levantar`. | — |
| 2026-12-07 08:25 | Claude (OK del operador: "para ambos por favor para fritz y para franco vidal") | local + `clipeo-pc` | Pasó a remoto **Facebook · Franco Vidal (id 8)** y **Facebook · Fritz / zapatillas_peru (id 7)** con `POST /publicaciones/cuentas/<id>/ejecucion`. Sus tokens de Página se copiaron a SSM. Franco no tenía nada en cola; Fritz tiene 50 clips, que se suben y encargan unos pocos por revisión, primero lo más próximo a salir. | "Volver a esta PC" en cada cuenta (cancela lo encargado y borra el token de SSM si no queda nada en curso). |
| 2026-12-07 | Operador + Claude | `clipeo` (lectura) | **Corrección:** la consola muestra la cuenta dentro de un "proyecto" (Curiosidad despertada / Curiosity Unlocked) de la organización `738370936078`, con límite de gasto de US$20 al mes (US$2 gastados). La página de etiquetas de costos da error desde esta cuenta, así que no se puede activar `proyecto`. Se descarta el presupuesto `clipeo-mensual`; los costos se revisan a pedido del operador (`ce get-cost-and-usage`, por servicio; comprobado que funciona). | — |
| 2026-12-07 09:00 | Operador | `clipeo-admin` | Integró el PR #82 (CLIP-112). Publicó `clipeo-boundary` **v3** (agrega `sns:Publish` sobre `clipeo-*`) y `clipeo-deployer` **v3** (agrega `sns:*` y `cloudwatch:*` sobre `clipeo-*`) con `create-policy-version --set-as-default` (el clasificador de permisos de Claude Code bloqueó que lo hiciera Claude). | `aws iam set-default-policy-version --version-id v2` en cada una |
| 2026-12-07 09:06 | Claude | `clipeo` | `sam deploy` (CLIP-112): creó el tema SNS `clipeo-alertas` y las alarmas `clipeo-dlq-con-mensajes` y `clipeo-publicador-errores`; actualizó los roles y las dos Lambdas (aviso por correo en el publicador, acción `salud` en la API). Comprobado con `clipeo-pc`: `salud` responde `dlq: 0`. | Volver al commit anterior de `template.yaml` y `sam deploy` |
| 2026-12-07 09:07 | Claude (correo dado por el operador en el chat) | `clipeo` | `aws sns subscribe` del correo del operador al tema `clipeo-alertas` (protocolo email). Queda pendiente de confirmación. El correo no se anota en el repo. | `aws sns unsubscribe --subscription-arn <arn>` (o el enlace de baja del correo) |
| 2026-12-07 09:09 | Operador + Claude | `clipeo` | El operador confirmó la suscripción. Claude mandó un aviso de prueba (`sns publish`, asunto "Clipeo: prueba de alertas (CLIP-112)"). | — |
| 2026-12-07 10:05 | Operador | — | Integró el PR #86 (CLIP-110: TikTok y YouTube desde AWS; cierra CLIP-111) y reinició `levantar` (columnas nuevas `conectada_en` y `token_remoto`). | — |
| 2026-12-07 10:08 | Claude | `clipeo` | `sam deploy` (CLIP-110): roles `clipeo-api-rol` (SSM `/clipeo/cuentas/*` y `/clipeo/apps/*`) y `clipeo-publicador-rol` (guarda el token renovado, lee `/clipeo/apps/*`, programa las verificaciones en el Scheduler), dentro de `clipeo-boundary`, sin tocar las políticas. Lambdas con los publicadores de TikTok y YouTube. | Volver al commit anterior de `template.yaml` y `sam deploy` |
| 2026-12-07 10:10 | Claude | `clipeo` | Prueba de humo (`humo.py`, cuenta ficticia `prueba_humo`): todo bien, terminó en `devolver` sin tocar ninguna plataforma. **Ese resultado mandó un correo de alerta** (CLIP-112) por la cuenta ficticia: es esperado. Después borró los ítems `humo-*` de la tabla y sus videos. DLQ vacía. | — |
