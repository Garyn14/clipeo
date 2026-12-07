# CLIP-112 · Alertas de la publicación remota (versión mínima)

> Épica de publicación delegada (spike CLIP-87, opción E). OK del operador el 2026-12-07 con la **opción C**:
> correo cuando algo falla en AWS, más la alerta en el panel al prender la PC.
> Fuera de esta versión: `docs/OPERACION.md` y el corte general de cuentas (quedan en CLIP-112 completo).

## Problema

Con la PC apagada, si un Reel no sale bien en AWS nadie se entera hasta prender la PC. Puede pasar porque el token
venció, porque no se pudo confirmar la publicación, porque el Scheduler no pudo disparar o porque la Lambda falló.

## Criterios de aceptación

1. Si un encargo termina en `error`, `sin_confirmar`, `devolver` o `reintentable`, llega un **correo** al operador en el
   momento. El correo lleva la plataforma, el cliente, el clip y el motivo, **nunca tokens**.
2. Si el Scheduler no logra disparar (mensaje en `clipeo-dlq`) o la Lambda `clipeo-publicador` falla, llega un
   **correo** (alarmas de CloudWatch).
3. Con la PC prendida, **Publicaciones** muestra una alerta en las cuentas en remoto si `clipeo-dlq` tiene mensajes.
   Los `error` y `sin_confirmar` remotos ya se ven hoy como en local.
4. La nota de revisión muestra la hora del próximo envío en **hora de Lima**. Antes, lo ya encargado salía en UTC.
5. Costo ≈ 0. Todo con nombre `clipeo-*` y nada del otro proyecto. El correo del operador **no** va al repo.

## Diseño técnico

**AWS (`infra/aws/template.yaml`)**
- Tema SNS `clipeo-alertas`. La suscripción de correo **no** va en la plantilla, porque el correo no debe estar en
  el repo. Se crea una vez con `aws sns subscribe --profile clipeo` y el operador la confirma con el enlace del
  correo. Sobrevive a los redespliegues.
- `clipeo-publicador`: al terminar con un resultado que no sea `en_bandeja`, publica el aviso en el tema. Lo mismo
  vale para `recuperar`. Si SNS falla, no cambia el resultado: el aviso nunca rompe una publicación.
- Alarmas `clipeo-dlq-con-mensajes` (SQS `ApproximateNumberOfMessagesVisible` > 0) y `clipeo-publicador-errores`
  (Lambda `Errors` > 0), las dos hacia el tema. Los datos faltantes cuentan como "sin problema".
- `clipeo-api`: acción nueva `salud`, que devuelve `{"dlq": n}`. Necesita `sqs:GetQueueAttributes` sobre la DLQ.

**IAM (cambio con la sesión `clipeo-admin` del operador, anotado en la bitácora)**
- `clipeo-boundary` v3: se agrega `sns:Publish` sobre `arn:aws:sns:*:*:clipeo-*`.
- `clipeo-deployer` v3: se agregan `sns:*` sobre `clipeo-*` (tema y suscripciones) y `cloudwatch:*` sobre
  `alarm:clipeo-*`.

**PC**
- `remoto_aws.EjecutorAws.salud()` llama a la acción `salud`. `delegada.sincronizar` la consulta en cada revisión y
  guarda el último valor en `delegada.salud_remota`. Si falla, no frena nada.
- `routers/publicaciones._alertas`: si la cuenta está en remoto y la DLQ tiene mensajes, agrega la alerta "el
  servicio remoto no pudo disparar N publicación(es): revisar `clipeo-dlq`".
- `delegada.encargar_cuenta`: la nota del próximo envío se convierte a hora de Lima.

## Riesgos

- Si la suscripción no se confirma, no llegan correos. El paso queda en la bitácora y en ESTADO como acción del
  operador.
- Un aviso por cada resultado puede sumar varios correos en una mala noche. Es aceptable en esta versión mínima;
  el resumen diario queda para después.
