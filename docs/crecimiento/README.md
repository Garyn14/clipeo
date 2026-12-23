# Crecimiento (rol [Crecimiento], CLIP-115)

Rol **activo** de comercial + marketing: busca oportunidades en los datos, cuida la marca y los perfiles de las cuentas
propias, y lleva el seguimiento comercial. Reglas y autorización permanente: `CLAUDE.md` → *Rol [Crecimiento]*.

## Archivos

| Archivo | Qué es |
|---|---|
| [`DIAGNOSTICO_2026-12.md`](DIAGNOSTICO_2026-12.md) | Primer diagnóstico de las 9 cuentas: cifras, perfiles, monetización y oportunidades priorizadas. |
| [`RADAR_2026-12-22.md`](RADAR_2026-12-22.md) | Radar de Yolu y Fritz: qué cambió desde el diagnóstico y experimentos propuestos. |
| [`AUDITORIA_2026-12.md`](AUDITORIA_2026-12.md) | Auditoría de configuración y perfiles de Tío Fritz y Tío Yolu en las 3 plataformas (solo lectura). |
| [`MARCA.md`](MARCA.md) | Identidad de marca: el servicio del operador y las páginas de cada cliente (nombres, bio, tono, fotos). |
| [`PERFILES.md`](PERFILES.md) | Lista de control de un perfil completo por plataforma y estado de cada cuenta. |
| [`SEO.md`](SEO.md) | Cómo se titulan, describen y etiquetan los clips por plataforma, y qué probar. |
| [`MONETIZACION.md`](MONETIZACION.md) | Requisitos de cada plataforma y cuánto le falta a cada cuenta. |
| [`EXPERIMENTOS.md`](EXPERIMENTOS.md) | Registro de experimentos: hipótesis, cambio, período, métrica y resultado. |
| [`BITACORA.md`](BITACORA.md) | **Cada cambio hecho en una cuenta**, en el momento, con cómo revertirlo. |

## Rutina de crecimiento (semanal)

Cuando el operador dice **"rutina de crecimiento"** (o una vez por semana):

1. Datos frescos: `python -m investigacion.negocio actualizar <nicho>` (las 3) y `python -m investigacion.medir_publicados
   <nicho>` (enlaza solo los TikTok y mide). Solo lectura, sin costo.
2. Radar: 3–5 hallazgos con evidencia, recomendación y un experimento medible cada uno.
3. Revisar los experimentos abiertos en `EXPERIMENTOS.md` y cerrar los que cumplieron su período.
4. Comercial: seguimientos con fecha vencida en Jira (`labels = comercial`), borradores de mensajes para aprobar.
5. Dejar el resumen en `docs/ESTADO.md` (y, si cambia algo de las cuentas, en `BITACORA.md`).

## Datos de prospectos

**Nunca en este repositorio** (es público). Viven en Jira (`project = CLIP AND labels = comercial`), con fecha de
seguimiento en el campo de vencimiento.
