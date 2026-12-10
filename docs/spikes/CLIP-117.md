# Spike CLIP-117 · Aviso de directo en vivo sin tener la PC encendida

**Fecha:** 2026-12-10 · **Rol:** [Líder técnico] · **Estado:** para revisión del operador.

## Respuesta corta

**Sí se puede, a costo 0 y con lo que ya existe en AWS.** La consulta que usa hoy el vigilante de la PC funciona igual
**desde AWS**. Se probó con los dos objetivos reales de Tío Yolu y TikTok respondió en menos de medio segundo, con
un resultado concluyente.

**Recomendación:**
- **Hoy mismo, sin código:** activar la campana de directos de TikTok (opción B).
- **Ticket de implementación:** una Lambda que cada 5 minutos revisa a los objetivos y **manda un correo por el tema
  `clipeo-alertas`**, que ya existe y ya te llega (opción A).

## Prueba real desde AWS

Con una Lambda temporal `clipeo-spike-vivo` (python 3.12, 256 MB, rol existente `clipeo-api-rol`), invocada 3 veces
con los 2 objetivos de `legacy/investigacion/tio_yolu/directos.yaml`. Se borró al terminar; está anotado en
`infra/aws/BITACORA.md`.

| Desde | Cómo se consulta | Resultado |
|---|---|---|
| PC | `api-live/user/room` con suplantación de Chrome (`curl_cffi`, como el vigilante) | HTTP 200, `status` 4 (sin directo), 0,6–0,7 s |
| PC | Igual, sin suplantación (`requests`) | Respuesta vacía: bloqueado |
| **AWS (Ohio)** | **Con suplantación de Chrome** | **HTTP 200, `status` 4, 0,1–0,5 s, en los 3 intentos** |
| AWS (Ohio) | Sin suplantación | HTTP 200 pero sin datos: no concluyente |

**Conclusiones:**
- **No hay bloqueo por IP de AWS**, siempre que se use la misma suplantación de navegador que la PC (`curl_cffi`,
  que entra en la Lambda: un paquete de 14 MB).
- **Falta probar el caso "en vivo" (`status` 2) desde AWS,** porque ningún objetivo estaba en vivo durante la prueba.
  Desde la PC, esa misma API ya dio `status` 2 en directos reales (2026-12-04, ver `captura/tipos_directo.py`), y
  la respuesta no depende de la IP. Se confirma en la primera semana del ticket de implementación.
- **Regla que ya usa la PC:** una respuesta vacía o un error **nunca** cuenta como "no está en vivo"; solo 2 y 4 son
  concluyentes.

## Comparación

| | A. Lambda + Scheduler + correo | B. Campana de TikTok | C. GitHub Actions / Cloudflare |
|---|---|---|---|
| **Qué es** | Cada 5 min consulta a los objetivos y avisa por `clipeo-alertas` al pasar de "no" a "en vivo" | Seguir al creador desde la cuenta del operador y activar la notificación de directos | Tarea programada fuera de AWS |
| **Costo** | **US$0** (cálculo abajo) | US$0 | US$0 |
| **Demora del aviso** | ≈ 2,5 min de media (5 como máximo) + ≈ 1 min del correo → **< 10 min** ✅ | Inmediato, si TikTok lo manda | GitHub: el cron se atrasa 5–30 min ❌ |
| **Confiable** | Sí, con la regla de 2 y 4 | TikTok no siempre manda las notificaciones de directo | Cloudflare (JS) no puede suplantar a Chrome como `curl_cffi`: es probable que lo bloqueen |
| **Multiplataforma** | Sí (Kick y otros, cuando el vigilante los soporte) | Solo TikTok | Sí |
| **Esfuerzo** | M | Ninguno | M |
| **Riesgos** | Cambios de TikTok en la API, que también afectan a la PC | Depende de la app y de la cuenta personal | Bloqueo; secretos fuera de AWS |

### Cálculo de costo de la opción A (capa gratuita permanente)

| Recurso | Uso al mes (cada 5 min, hasta 10 objetivos) | Gratis al mes | ¿Entra? |
|---|---|---|---|
| EventBridge Scheduler | 8.640 invocaciones | 14 M *(cifra conocida; confirmar en la consola)* | ✅ |
| Lambda: invocaciones | 8.640 | 1 M | ✅ |
| Lambda: cómputo | 8.640 × ≈ 3 s × 0,25 GB ≈ 6.500 GB-s | 400.000 GB-s | ✅ |
| SNS: correos | Unos pocos (uno por directo) | 1.000 | ✅ |
| Parameter Store (estándar) | 1–2 parámetros | Gratis | ✅ |
| Logs de CloudWatch | Unos MB | 5 GB | ✅ |

> Ojo: el presupuesto de US$1 de la etiqueta `proyecto=clipeo` sigue siendo la red de seguridad. No se usan créditos.

## Diseño propuesto para el ticket de implementación (opción A)

1. **Lista de objetivos sin duplicar a mano:** cuando el operador guarda los objetivos en el panel (Directos), el
   backend publica la lista en el parámetro `/clipeo/directos/objetivos` (plataforma, usuario, activo). La PC ya puede
   escribir en `/clipeo/*`.
2. **Lambda `clipeo-vigia`** (en el stack `clipeo-publicacion`, con `curl_cffi` empaquetado): por cada objetivo
   activo, consulta `api-live` y guarda el último estado en `/clipeo/directos/estado`.
3. **Aviso solo en la transición** de "no en vivo" (4) a "en vivo" (2): **un correo por directo**, sin repetirlo
   mientras siga en vivo. Las respuestas no concluyentes no cambian el estado. Asunto: "🔴 @objetivo está EN VIVO —
   prende la PC".
4. **EventBridge Scheduler** cada 5 min (configurable). Se puede limitar a una franja horaria si los directos tienen
   horario.
5. **Canal:** el tema SNS `clipeo-alertas`, que ya existe y ya tiene tu correo suscrito. Llega como notificación de
   Gmail al celular. Si se quiere un aviso más fuerte, un bot de Telegram (gratis; el bot lo crea el operador).

### Extra opcional: prender la PC sin ir a prenderla
- **"Encender al volver la energía"** (BIOS) + **enchufe inteligente** (~US$10, el único gasto): se enciende la PC
  desde el celular. Además hace falta que **`levantar` arranque solo** al iniciar Windows (tarea programada), un
  ticket pequeño.
- **Wake-on-LAN desde fuera de casa:** necesita configurar el router o una VPN; es más frágil. No se recomienda por
  ahora.

## Decisiones para el operador

- ¿Activas hoy la campana de TikTok (B) para los dos objetivos de Yolu?
- ¿Se crea el ticket de implementación de la opción A?
- ¿Te interesa el extra (enchufe inteligente + `levantar` al iniciar)?
