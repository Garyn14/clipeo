# CLIP-109 · Publicación delegada, etapa 2: AWS y publicador remoto de Facebook

> Ticket de la épica de publicación delegada (spike [CLIP-87](../spikes/CLIP-87.md), opción E, migración cuenta por
> cuenta). Sigue a CLIP-108 (modo por cuenta, estado `encargada`, remoto simulado). Diseño aprobado por el operador
> el 2026-12-06 ("Aprobado, procede"). **Implementado y desplegado** el 2026-12-06 (stack `clipeo-publicacion`);
> falta la credencial `clipeo-pc` del operador y la demo con una Página real.

## Objetivo y demo

Una cuenta de **Facebook** de un cliente pasa a "Servicio remoto". **Con la PC apagada**, su Reel sale a la hora
encargada; al prender la PC el clip figura "Publicado (remoto)". Las otras 8 cuentas siguen en esta PC.

Fuera de alcance: TikTok y YouTube (CLIP-110), cancelar en el remoto real al volver a local más allá de lo que ya
hace el contrato (CLIP-111), alertas y corte general (CLIP-112).

## Diseño técnico ([Líder técnico])

### Piezas en AWS (stack `clipeo-publicacion`, `us-east-2`, SAM)

```
PC (backend)                       AWS (cuenta compartida, todo clipeo-*)
────────────                       ─────────────────────────────────────
remoto_aws.py ──invoke──▶ λ clipeo-api ──▶ DynamoDB clipeo-encargos
   │                          │  └──────▶ Scheduler (grupo clipeo): 1 programación por encargo
   │◀─ URL firmada (PUT) ─────┘  └──────▶ SSM /clipeo/cuentas/<id> (token, SecureString)
   └──PUT video──▶ S3 clipeo-videos-<cuenta>      │ a la hora
                                                  ▼
                                    λ clipeo-publicador ──▶ Facebook Graph API (Reels)
                                                  └──▶ DynamoDB (resultado + eventos), borra el video
                                    Scheduler sin poder invocar → SQS clipeo-dlq
```

| Pieza | Decisión |
|---|---|
| **Sin endpoint público** | La PC llama a la Lambda `clipeo-api` con `lambda:InvokeFunction` (boto3); no hay API Gateway ni URL pública. Menos superficie y menos permisos. |
| `clipeo-api` | Acciones `subir` (devuelve URL firmada de S3 para el video, 15 min), `encargar`, `cancelar`, `consultar`, `cuenta` (guarda/borra el token de una cuenta en SSM). |
| `clipeo-encargos` (DynamoDB) | Clave `id`. Guarda versión, estado (`programado`/`enviando`/`terminado`/`cancelado`), hora, cuenta, texto, metadatos, `publish_id`, resultado y eventos. Modo **provisionado** (2 RCU/2 WCU, dentro del gratis siempre). Toda transición es **condicional** (versión y estado): es lo que impide duplicados. |
| Scheduler | Una programación de una sola vez por encargo (`clipeo/<id>`, `at(...)` en UTC), `ActionAfterCompletion=DELETE`, **0 reintentos**, DLQ `clipeo-dlq`. Reprogramar = actualizar la misma programación. Payload: `{id, version}`. |
| `clipeo-publicador` | Al dispararse: `programado → enviando` solo si la versión coincide (una programación vieja no publica nada); baja el video de S3 a `/tmp`, lee el token de SSM y ejecuta **el mismo `PublicadorFacebook` de la PC** (`facebook.py`). Anota `publish_id` apenas Meta lo da. Al terminar: `terminado` + resultado y borra el video. Timeout 15 min (el sondeo de Meta es de hasta 10). |
| Recuperación | Si un encargo sigue `enviando` más de 16 min (la Lambda murió), `consultar` lanza `clipeo-publicador` en modo **recuperar** con `PublicadorFacebook.recuperar` (pregunta a Meta por el `publish_id`): nunca reenvía a ciegas. |
| S3 `clipeo-videos-<cuenta>` | Privado, cifrado SSE-S3, bloqueo de acceso público, ciclo de vida: borra a los 30 días (la cola de una cuenta puede abarcar más de una semana) (red de seguridad; el publicador lo borra al terminar). |
| Tokens | SSM Parameter Store **SecureString** `/clipeo/cuentas/<cuenta_id>` (clave administrada `aws/ssm`, gratis). El token de Página de Facebook no vence: la PC lo copia al pasar la cuenta a remoto y lo borra al volver a local. Nunca va a eventos ni logs. |
| Permisos | Cada función con su rol mínimo **y** el límite `clipeo-boundary` (Globals `PermissionsBoundary`). Logs con retención de 14 días. Etiqueta `proyecto=clipeo` en todo. |
| Costo | Todo dentro del nivel gratis (Lambda, Scheduler, DynamoDB provisionado, SQS); S3 y salida a internet: centavos. Presupuesto `clipeo-mensual` de US$1 al primer despliegue. |

### Resultado del publicador → contrato de CLIP-108

Igual que el remoto simulado: entregado → `en_bandeja`; `ErrorEnvio` REINTENTABLE → `reintentable`; RECONECTAR →
`devolver` + cuenta `reconectar`; PAUSAR → `devolver` + `pausar`; SIN_CONFIRMAR → `sin_confirmar`; ERROR → `error`.
`delegada.traer_resultados` ya aplica todo eso: **no cambia**.

### Del lado de la PC

- `remoto_aws.py`: `EjecutorAws` (implementa `remoto.Ejecutor`, `solo_cuentas_simuladas = False`). `encargar` sube
  el video **una sola vez** por encargo (versión 1; las reprogramaciones solo cambian hora) y luego invoca
  `encargar`. Errores de red o credenciales → `RemotoNoDisponible` (se reintenta en la próxima revisión, como hoy).
- `PUBLICACION_REMOTO=aws` + `PUBLICACION_AWS_PERFIL` (por defecto `clipeo-pc`) y región `us-east-2`. Dependencia
  nueva: `boto3`.
- `delegada.cambiar_ejecucion`: con el ejecutor AWS solo acepta **Facebook** en esta etapa (409 para TikTok/YouTube
  hasta CLIP-110). Al pasar a remoto copia el token a SSM (acción `cuenta`); al volver a local lo borra.
- Antes de encargar, la PC valida la duración (3–90 s) con ffprobe: en Lambda no hay ffprobe.
- `facebook.py`: el import de `env_manager` pasa a ser perezoso (solo lo usa el OAuth) para que el publicador corra
  en Lambda sin el resto del backend. Sin cambios de comportamiento.

### Credencial de la PC (`clipeo-pc`)

La PC necesita una credencial **permanente** (publica sola, sin que nadie inicie sesión). Usuario IAM `clipeo-pc`
con **un solo permiso**: `lambda:InvokeFunction` sobre `clipeo-api`. Ni S3 (usa la URL firmada), ni SSM, ni nada
más. Lo crea el operador (Claude no crea usuarios ni llaves) y guarda su llave con
`aws configure --profile clipeo-pc`. Si esa llave se filtrara, solo permitiría encargar publicaciones en las
cuentas que ya están en remoto: se revoca desde IAM en un clic.

### Código y despliegue

- `infra/aws/template.yaml` (SAM), `infra/aws/funciones/` (`api.py`, `publicador.py`, `almacen.py`).
- `infra/aws/empaquetar.py`: arma `infra/aws/.build/` (ignorado por git) copiando `base.py`, `facebook.py` y las
  funciones, e instala `requests` con `pip --target --python-version 3.13 --only-binary=:all:`. Así no hace falta
  Docker ni Python 3.13 en la PC (hoy 3.10). Runtime `python3.13`, arquitectura `arm64` (más barata).
- `sam deploy --profile clipeo --region us-east-2` con `samconfig.toml` en el repo (sin secretos). Bucket de
  artefactos propio `clipeo-sam-<cuenta>` (no el `aws-sam-cli-managed-default`, que el rol no puede crear).

### Pruebas

- Unitarias con `moto` (DynamoDB, S3, SSM, Scheduler) y Facebook simulado: encargar/reprogramar/cancelar
  condicionales, versión vieja que no publica, recuperación de `enviando`, mapeo de resultados, el token nunca en
  eventos. `EjecutorAws` con la Lambda simulada. La suite completa en verde en el CI (sin AWS real).
- Prueba real: despliegue + un encargo a una hora cercana en la cuenta elegida para la demo.

### Orden

1. Plantilla, funciones y empaquetado + tests → despliegue (perfil `clipeo`).
2. `EjecutorAws` + cambios en `delegada` / `facebook.py` + tests.
3. Operador: crea `clipeo-pc` y su perfil; `PUBLICACION_REMOTO=aws`; reinicia `levantar`.
4. Demo con una cuenta de Facebook.

### Riesgos

| Riesgo | Mitigación |
|---|---|
| La organización de AWS dueña de la cuenta cambia el SCP o accede a la cuenta | Confirmar que la organización es del operador antes de copiar tokens de clientes. |
| Meta ve una IP de AWS distinta a la de la PC | Es la API oficial con token de Página; no depende de la IP. Se valida en la demo. |
| Lambda muere a media publicación | `publish_id` anotado antes de subir + recuperación que pregunta a Meta. |
| Doble publicación al reprogramar | Transición condicional por versión; una programación vieja no publica. |
| Un error del rol de Clipeo toca el otro proyecto | Rol `clipeo-deployer` limitado a `clipeo-*` y `clipeo-boundary` en todo rol creado (comprobado). |
