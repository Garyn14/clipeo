# Perfiles completos

Lista de control de un perfil completo por plataforma. El estado de cada cuenta está en el diagnóstico; cada cambio se
anota en [`BITACORA.md`](BITACORA.md).

## Acceso a las cuentas (operador, 2026-12-09)

Se trabaja en el perfil de Chrome **CLIPEO** (con Claude in Chrome), donde ya están registradas las cuentas de Google
de los clientes; TikTok y YouTube entran con su Google. **No se inicia sesión**: solo se **cambia de cuenta** (selector
de cuentas de Google, "Cambiar de cuenta" en TikTok/YouTube) hacia la del cliente que toca. Facebook: las Páginas
están en el mismo Facebook del operador. Si una sesión venció, se avisa al operador.

> **2026-12-12, reemplaza lo de cerrar sesión en TikTok:** cada cuenta de TikTok tiene **su propio Chrome** con Playwright por CDP (ver [NAVEGADOR.md](NAVEGADOR.md)). En TikTok **ya no se cierra sesión** para cambiar de cuenta. Lo que sigue aplica a YouTube.

**TikTok y YouTube entran con "Continuar con Google" (operador, 2026-12-10)** — vale para **todas** las cuentas de
clips: las credenciales de Google ya están guardadas en el perfil CLIPEO, así que para pasar de una cuenta a otra en
**TikTok web** (que no tiene "cambiar cuenta") se **cierra la sesión actual → Iniciar sesión → Continuar con Google →
se elige la cuenta de Google del cliente** en el selector. No se escribe ninguna contraseña. Si Google pidiera
contraseña, código o un permiso nuevo (pantalla de consentimiento), se para y se avisa al operador. Al terminar se
deja abierta la cuenta que corresponda (por defecto, la de Fritz).

## Lista de control (todas las plataformas)

- [ ] **Nombre** con la convención de marca (ver [`MARCA.md`](MARCA.md)).
- [ ] **Usuario/handle** reconocible (si la plataforma deja cambiarlo sin perder historial).
- [ ] **Foto de perfil** de la marca (misma en las 3 plataformas del cliente).
- [ ] **Bio/descripción**: qué es la cuenta ("Lo mejor de <cliente>"), frecuencia ("clips todos los días") y llamado a
  la acción (seguir, ir al canal del creador).
- [ ] **Crédito al creador**: link o mención a la cuenta original del cliente (R-01: transparencia).
- [ ] **Links cruzados**: TikTok ↔ YouTube ↔ Facebook del mismo cliente.
- [ ] **Portada/banner** (YouTube y Facebook).
- [ ] **Categoría** correcta (Facebook: "Creador digital" o "Entretenimiento"; YouTube: "Entretenimiento").

## Por plataforma

| Plataforma | Dónde se edita | Notas |
|---|---|---|
| TikTok | App o web → Editar perfil (**el web solo edita foto, usuario, nombre y bio; el link en bio solo desde la app**, verificado el 2026-12-09) | Link en bio solo con 1.000 seguidores (cuenta personal) o cuenta de empresa; el nombre se puede cambiar cada 7 días. |
| YouTube | YouTube Studio → Personalización | Descripción, links (hasta 14), banner, marca de agua; el handle se cambia con límites. |
| Facebook | Página → Editar detalles / Panel profesional | Categoría, bio (101 caracteres), sitio web, botón de acción, portada. |

Datos de plataforma a confirmar en cada cuenta al hacer el cambio (las reglas cambian).

## Criterios del operador (2026-12-09)

- **Las cuentas son del operador, no del creador.** El nicho es *negocios y emprendedores en general* y la cuenta reúne a varios creadores; el modelo de referencia es @foresstclips en TikTok. Las bios no se atan a una persona ni a un rubro.
- **Textos cortos y directos:** la gente no lee. Una o dos líneas de qué es la cuenta y una llamada a negocios.
- **No se etiqueta al creador en la descripción de los clips por ahora;** se mantienen los hashtags. Etiquetar queda como idea de experimento.
- **Idea:** juntar en **un solo link** (link en bio) las otras cuentas y el contacto, para que todo se vea unificado. Pendiente de decidir la herramienta.

## Tipo de cuenta en TikTok (2026-12-10)

- **TikTok · Fritz (@nandoclips93) es cuenta de empresa, sin que nadie la haya cambiado:** el operador nunca la pasó
  a empresa y no hay registro de cuándo cambió. Pudo ser un cambio de TikTok o haber quedado así al crearla. Se
  detectó en la auditoría del 2026-12-09.
- **Pasar una cuenta a empresa hoy (TikTok · Yolu, 2026-12-10):** ya no es un toque. La app muestra un
  **"Business registration"** con dirección real, web opcional y "Industry with audience restrictions" (= *None*
  para clips). **Se detiene** si pide RUC, documentos, datos bancarios o aceptar términos comerciales: eso es
  verificación de empresa y excede lo necesario (solo se busca poder poner el link en la bio).
- Las cuentas personales tienen link en la bio recién desde los 1.000 seguidores; las de empresa, sin mínimo
  (sujeto a la región).
