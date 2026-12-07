# CLIP-110 · TikTok y YouTube publicando desde AWS (diseño técnico)

> Publicación delegada, etapa 3 (spike CLIP-87, opción E). Viene después de CLIP-109 (Facebook en AWS, Finalizada)
> y de CLIP-112 (alertas, Finalizada). Estado: **diseño aprobado (2026-12-07); implementado** en la rama `clip-110-tiktok-youtube-remoto` (pendiente de integrar, desplegar y demo).

## 1. Qué cambia respecto de Facebook

En Facebook el token de la Página **no vence**: la PC lo copia una vez a AWS y listo. En TikTok y YouTube no
es así:

| | TikTok | YouTube |
|---|---|---|
| Token de acceso | vence en **24 h** | vence en **1 h** |
| Renovación | con `refresh_token` (365 días) + `client_key/secret` de la app | con `refresh_token` + `client_id/secret` de la app |
| ¿La renovación cambia el `refresh_token`? | **Puede cambiarlo** (TikTok lo devuelve en cada renovación) | No |
| Tiempo de un envío | subida por partes + espera de `SEND_TO_USER_INBOX` (hasta 10 min) | subida reanudable (hasta 10 min) + espera de `processed` (hasta 10 min) |

De ahí salen los tres problemas que resuelve este diseño:

1. **Dueño único del token.** Si la PC y AWS renovaran por separado, una de las dos podría quedarse con un
   `refresh_token` viejo (TikTok) y la cuenta pediría reconexión.
2. **Secretos de la app.** Para renovar, AWS necesita `client_key/secret` (TikTok) y `client_id/secret`
   (YouTube), que hoy solo están en el `.env` de la PC.
3. **Límite de 15 min de la Lambda.** Un envío de YouTube puede pasar de 15 min (subida + procesamiento).

## 2. Diseño

### 2.1 Dueño único del token (cuenta por cuenta)

- **En remoto, el token es de AWS.** AWS renueva cuando hace falta (antes de publicar, igual que `_asegurar_token`
  de la PC) y guarda el token nuevo en SSM (`/clipeo/cuentas/<plataforma>/<nicho>`, SecureString). La PC **no
  renueva** una cuenta en remoto, tampoco al recuperar envíos viejos (`motor.recuperar` usa el token sin renovarlo
  si la cuenta está en remoto).
- **Cada conexión lleva un sello** (`conexion`): la fecha del último OAuth en la PC (columna nueva
  `cuentas.conectada_en`). AWS guarda el sello junto al token y **solo acepta un token de la PC si su sello es
  más nuevo** que el que tiene. Así, si se reinicia el backend, la PC no pisa con su copia vieja el token que AWS
  ya renovó, y al reconectar en la PC el token nuevo sí llega a AWS.
- **Al volver a local, el token vuelve a la PC.** Acción nueva `devolver_cuenta` en `clipeo-api`: devuelve el token
  vigente, la PC lo guarda en su base y AWS borra el parámetro. Esto cierra también **CLIP-111** (hoy el token puede
  quedar en SSM). Si al volver queda algo en curso en AWS, el parámetro se borra cuando ese encargo termina.
- Si AWS no puede renovar (token revocado), el resultado es `devolver` + `reconectar` (como Facebook): llega el
  correo de CLIP-112 y la PC marca la cuenta para reconectar.

### 2.2 Secretos de la app en AWS

- Parámetros `/clipeo/apps/tiktok` y `/clipeo/apps/youtube` (SecureString). La PC los envía con una acción nueva
  `app` al pasar la primera cuenta de esa plataforma a remoto, y otra vez si cambian en Configuración (huella, como
  los tokens). Nunca se registran ni se muestran.
- Los publicadores (`tiktok.py`, `youtube.py`) ya leen las credenciales con `credenciales()`. En la Lambda se
  inyecta una función que las lee de SSM en vez del `.env` (mismo patrón que `facebook.credenciales`, que hoy
  importa `dotenv` adentro de la función).

### 2.3 Envíos largos: publicar y verificar en dos pasos

- `clipeo-publicador` publica (init + subida, anota el `publish_id` apenas lo hay) y espera la confirmación
  **solo mientras le quede tiempo** (`context.get_remaining_time_in_millis()` > 90 s).
- Si se acaba el tiempo sin confirmación, el encargo pasa a **`verificando`** y se programa un disparo
  `{"id", "modo": "verificar"}` a los 5 min (mismo Scheduler, con la DLQ). Ese disparo consulta el estado
  (`consultar` de TikTok, `_estado_video` de YouTube) y **nunca reenvía**. Hasta 6 verificaciones (~30 min);
  después, `sin_confirmar` (con correo).
- Para la PC, `verificando` es como `enviando`: sigue `remoto_pendiente` y nada lo envía localmente.

### 2.4 Lo que no cambia

- La PC sigue decidiendo la hora (horarios, `max_por_dia`, separación, regla nocturna): mismo `delegada.plan`.
- Mismo contrato (`remoto.py`), mismas tablas, mismos videos en S3 (30 días), mismas alertas por correo.
- `PLATAFORMAS` pasa de `("facebook",)` a `("facebook", "tiktok", "youtube")` en la API, el publicador y
  `remoto_aws.py`. El paquete de la Lambda suma `tiktok.py` y `youtube.py` (`empaquetar.py`).
- IAM: `clipeo-publicador-rol` necesita `ssm:PutParameter` sobre `/clipeo/cuentas/*` (para guardar el token
  renovado) y `ssm:GetParameter` sobre `/clipeo/apps/*`; `clipeo-api-rol`, `ssm:GetParameter` (devolver la
  cuenta) y `PutParameter` sobre `/clipeo/apps/*`. El límite `clipeo-boundary` ya permite SSM sobre `/clipeo/*`:
  **no hace falta tocar las políticas del operador**.

## 3. Criterios de aceptación

1. Una cuenta de TikTok y una de YouTube pasan a remoto y publican a su hora con la PC apagada (borrador en la
   bandeja de TikTok; video `processed` y público en YouTube).
2. Con la PC apagada más de 24 h, TikTok sigue publicando: AWS renovó el token sola, y al prender la PC no se
   pisa el token renovado.
3. Reconectar la cuenta en la PC mientras está en remoto lleva el token nuevo a AWS.
4. Volver a local trae el token vigente a la PC y borra el de AWS (CLIP-111).
5. Un envío de YouTube que tarda más de 15 min termina confirmado por la verificación posterior, sin reenviar.
6. Ningún token ni secreto queda en logs, eventos, correos ni en el repo. Tests con moto y requests-mock, como en
   CLIP-109.

## 4. Riesgos y preguntas abiertas

- **YouTube en modo "Testing"**: si el proyecto de Google Cloud está en modo prueba, Google invalida el
  `refresh_token` cada **7 días** (pasa igual en local). Hay que verificarlo en la pantalla de consentimiento de
  Google Cloud antes de pasar YouTube a remoto; si es así, conviene publicar la app (sin verificación para uso
  propio) o asumir una reconexión semanal.
- **Cuota de YouTube**: 10.000 unidades al día y por proyecto, ~1.600 por subida (≈6 videos/día entre todas las
  cuentas). No cambia por publicar desde AWS, pero un reintento de más gasta cuota.
- **TikTok desde IPs de AWS**: el bloqueo que vimos en TikTok fue del sitio web (directos), no de la API oficial. Se
  prueba con una sola cuenta antes de pasar las otras.
- **Rotación del `refresh_token` de TikTok**: la cubre el dueño único (2.1); los tests simulan que TikTok
  devuelve un `refresh_token` distinto en cada renovación.

## 5. Plan de implementación y despliegue

1. Código + tests (un commit `CLIP-110:`), PR, integración del operador y `sam deploy` (anotado en la bitácora).
2. Prueba de humo con cuenta ficticia (`humo.py`, sin tocar TikTok ni YouTube).
3. **Demo progresiva**: primero **TikTok · Tío Yolu** (borradores en la bandeja, bajo riesgo) una noche; con OK,
   **YouTube · Tío Yolu**; con OK, el resto (Fritz y Franco). Cada paso, anotado en la bitácora.
4. Con las 9 cuentas en remoto y una semana sin problemas, se cierra la épica (lo local queda como respaldo con un
   clic, como se acordó en CLIP-87).

Estimación: un sprint corto (2–3 días de desarrollo + 3 noches de demo progresiva).
