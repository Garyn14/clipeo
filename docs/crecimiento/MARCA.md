# Identidad de marca

Dos niveles: **el servicio del operador** (lo que ve un prospecto) y **las páginas de clips de cada cliente** (lo que
ve la audiencia). Decisión del operador (2026-12-09): el rol cuida **los dos**.

## 1. Las páginas de clips (estado al 2026-12-09)

| Cliente | TikTok | YouTube | Facebook |
|---|---|---|---|
| Tío Fritz (`zapatillas_peru`) | @nandoclips93 (sin nombre visible registrado) | NandoClips👟 | NandoClips-zpt |
| Franco Vidal (`franco_vidal`) | @nandoclips76 · "nandoClips 📹" | NandoClips Vidal | Nandofranclips |
| Tío Yolu (`tio_yolu`) | @nandoclips08 · "nandoClips 🔴" | nandoClips 🔴 | NandoClips-yol |

**Hallazgo:** la marca **NandoClips** se usa en las 9, pero con **5 escrituras distintas** (`NandoClips`, `nandoClips`,
`Nandofranclips`, con y sin guion, emojis distintos) y sin decir de quién son los clips. Quien ve dos cuentas no sabe
que son de la misma "casa" ni de qué creador es cada una.

**Aprobada por el operador el 2026-12-19** (rige también la placa final y la marca de agua de V3, CLIP-142): el nombre es
**NandoClips + una palabra de jerga peruana**, sin el creador, porque una cuenta puede llevar a **uno o más clientes**. El
distintivo y el color son **de la cuenta**, no del cliente. Los íconos se descartaron: no dicen nada a quien no nos conoce.

| Cuenta que hoy lleva a | Nombre visible | Color de la cuenta |
|---|---|---|
| Tío Yolu | `NandoClips Vacilón` | Rojo `#FF2D2D` |
| Tío Fritz | `NandoClips Chamba` | Amarillo `#FFD600` |
| Franco Vidal | **Fuera de alcance por ahora** (operador, 2026-12-19); ideas: Candela o La Firme | Azul (tono a fijar al integrar) |

**Logo (operador, 2026-12-19): el sticker.** NANDO en blanco y el distintivo en el color de la cuenta, en Anton, inclinado.
Es el mismo en la marca de agua, la placa, la foto de perfil y la portada; una cuenta nueva solo cambia palabra y color. Lo
dibuja `marca.sello` (`legacy/edicion_video/marca.py`). Reemplaza las fotos actuales, que no tienen nada en común (la de Chamba,
además, lleva una zapatilla con un diseño de otra marca). **Subidas el 2026-12-20** con OK del operador
en YouTube y Facebook de Vacilón y Chamba (foto y portada). **Pendiente:** la foto en TikTok de las dos (un captcha frenó el cambio).

**Estado (2026-12-19):** YouTube y Facebook de Yolu y Fritz, aplicado. **Pendiente (ticket CLIP-143):** TikTok de Yolu y Fritz,
desde el 2026-12-26 (límite de 7 días; sigue con `NandoClips · <Creador>`). Las cuentas de Franco Vidal no se tocan.

**Propuesta original (reemplazada el 2026-12-19 en lo del nombre):**
- Nombre visible: **`NandoClips · <Creador>`** en las 3 plataformas (p. ej. `NandoClips · Tío Fritz`), con un emoji
  fijo por cliente al final si se quiere distinguir (👟 Fritz, 🔴 Yolu, 📹 Franco).
- Foto de perfil: un mismo sello "NandoClips" con el color o emoji del cliente.
- Bio base: *"Los mejores momentos de <Creador> 🎬 Clips nuevos todos los días · Canal oficial del creador: <link>"*.
- Los usuarios/handles (`@nandoclips93`, etc.) **no se cambian** por ahora: cambiarlos rompe enlaces y la medición
  (`tiktok_perfil` en el YAML); se evalúa aparte.

## 2. El servicio del operador (para prospectos)

**Pendiente de definir con el operador:** nombre comercial del servicio (¿"NandoClips" también, o "Idea Millonaria",
que es el nombre del panel?), una cuenta/página de presentación con ejemplos y cifras (vistas logradas por cliente), y
un mensaje de una línea ("Convertimos tus directos en clips que se publican solos en TikTok, YouTube y Facebook").
El diagnóstico propone el primer paso.
