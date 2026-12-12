---
name: revision-aws
description: Barrido de solo lectura de la operación de Clipeo en AWS y su entorno — correos de alertas en Gmail, vigía de directos, publicaciones (PC + AWS), DLQ y costos (estos, como mucho una vez por semana). Anota la revisión en infra/aws/BITACORA.md y da un resumen con ✅/⚠️. Usar cuando el operador diga "revisa aws", "barrido de aws" o pida verificar correos de AWS, publicaciones y costos juntos.
---

# Revisión de AWS (`revisa aws`)

Revisión **de solo lectura**. Se definió el 2026-12-12 a partir de la primera revisión completa. No cambia nada en AWS, en las cuentas ni en Jira. Si encuentra algo que arreglar, lo **propone** y espera el OK del operador.

## Reglas
- Siempre `--profile clipeo` y `--region us-east-2`. Cost Explorer va en `us-east-1`. **Nunca** usar el perfil `default` ni tocar nada del otro proyecto (stack `dra-satipo-cuenta`). Ver `infra/aws/README.md`.
- En Git Bash, anteponer `MSYS_NO_PATHCONV=1` a los comandos con rutas `/clipeo/...` (SSM, log groups).
- Si `aws sts get-caller-identity --profile clipeo` falla por credenciales, **no iniciar sesión**. Pedir al operador que ejecute `aws login --profile clipeo-admin` y seguir después.
- **Costos: como mucho una vez por semana.** Cada llamada a Cost Explorer cuesta US$0,01. Mirar en `infra/aws/BITACORA.md` la fecha de la última fila que diga "Costos". Si fue hace menos de 7 días, saltar el paso 5, salvo que el operador pida costos explícitamente.
- Los datos personales (correos, prospectos) no van al repo. En la bitácora, solo cifras y estados.

## Pasos

### 1. Correos de alertas (Gmail)
Usar el conector de Gmail con `search_threads` y la consulta `from:no-reply@sns.amazonaws.com newer_than:<días desde la última revisión, mínimo 3>d`. Clasificar los correos:
- **Directo en vivo** (asunto "… esta EN VIVO …"): para cada uno, comprobar si se grabó. Buscar `stream_data/directo_<nicho>_<usuario>_<fecha>*`. Si no hay carpeta, ese directo se perdió.
- **No se publicó (error)**: plataforma, cliente y motivo.
- **Claude Code sin sesión**: ver si el pipeline ya funciona (paso 3).
- Señalar los que siguen **sin leer** (etiqueta `UNREAD`).

### 2. Vigía de directos
```bash
P="--profile clipeo --region us-east-2"; export MSYS_NO_PATHCONV=1
aws ssm get-parameter --name /clipeo/directos/objetivos $P --query Parameter.Value --output text   # objetivos + latido de la PC
aws ssm get-parameter --name /clipeo/directos/estado $P --query "[Parameter.Value,Parameter.LastModifiedDate]" --output text
aws logs filter-log-events --log-group-name /aws/lambda/clipeo-vigia --start-time <ms hace 24 h> --filter-pattern avisos $P --query "events[-5:].message" --output text
```
Reportar:
- cuántas cuentas vigila;
- si el latido de la PC es reciente;
- qué directos avisó;
- las cuentas que **siempre** dan `None` (no concluyente): de esas nunca llega aviso.

### 3. Publicaciones
**DLQ:**
```bash
aws sqs get-queue-attributes --queue-url $(aws sqs get-queue-url --queue-name clipeo-dlq $P --query QueueUrl --output text) --attribute-names ApproximateNumberOfMessages $P --query Attributes --output text
```
Debe dar 0. Si no, ver la sección "Alertas" de `infra/aws/README.md`.

**Base local** `data/publicacion.db` (SQLite, tabla `publicaciones`):
- Estados por `plataforma, nicho, estado`.
- Confirmadas por día y plataforma en los últimos 5 días (`substr(confirmada_en,1,10)`). Hoy lo esperado es **4 por cuenta al día** (tope diario).
- Errores recientes: `error_codigo` no nulo, o estado en `error`, `sin_confirmar`, `devolver` o `reintentable`, de los últimos 4 días.
- Para el estado `encargada` (está en AWS): cuántas hay y su `max(remoto_hora)`. Esa es **la fecha hasta la que alcanza la cola**. Si falta menos de 3 días, avisar que hay que procesar material nuevo.
- `en_cola` en una cuenta remota: son clips que la PC todavía no subió a AWS. Se suben con la PC prendida.

Los avisos del pipeline (sesiones con error) se ven en el panel, en "Errores", o en `legacy/backend/runs_logs/runs.json`: `returncode` distinto de 0 en los últimos días.

### 4. Alarmas
El rol `clipeo-deployer` **no** tiene `cloudwatch:DescribeAlarms`: no intentarlo. Las alarmas avisan por el mismo correo, así que el paso 1 las cubre.

### 5. Costos (solo si toca, ver las reglas)
Escribir en el scratchpad un filtro `{"Dimensions":{"Key":"RECORD_TYPE","Values":["Usage"]}}` y hacer, en `us-east-1`, **como mucho 3 llamadas**:
1. `aws ce get-cost-and-usage` del mes en curso, agrupado por `RECORD_TYPE`: uso, créditos y neto de **toda la cuenta**.
2. La misma consulta con el filtro de uso, agrupada por `SERVICE`: separar lo de Clipeo (S3, Lambda, DynamoDB, SNS, SQS, Scheduler, CloudWatch) de lo del otro proyecto (EC2, VPC, …).
3. Opcional: el mes anterior agrupado por `RECORD_TYPE`, para comparar.

El rol **no** tiene `ce:GetCostForecast` ni acceso a los créditos restantes: no intentarlo. La etiqueta `proyecto` todavía no está activada en Billing, así que agrupar por ella no separa nada.

### 6. Bitácora y resumen
- Agregar **una fila** al final de `infra/aws/BITACORA.md`: `| <fecha> | Claude (revisión pedida por el operador) | clipeo | Solo lectura. <hallazgos en una línea por tema> | — |`.
- Entra por una rama `docs-revision-aws-<fecha>` y un PR de solo documentación. `main` está protegido.
- **Resumen al operador**, con una sección por tema y ✅ o ⚠️:
  1. correos (y directos perdidos);
  2. vigía;
  3. publicaciones (por día, errores, DLQ, hasta cuándo alcanza la cola);
  4. costos (o "no tocaba esta semana");
  5. qué necesita su acción.
