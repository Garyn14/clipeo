# CLIP-129: dónde se pierde calidad de imagen (2026-12-22)

**Conclusión:** la mayor pérdida está en el **video de entrada**, no en el corte. El clip siempre sale en 1080×1920, pero
muchas veces agrandando una imagen más chica. Había además un error propio al bajar videos verticales (CLIP-146).

## Por etapa

| Etapa | Medido | Efecto |
|---|---|---|
| Directos de TikTok | 37 de 37 grabaciones en 640×1280, ~1 Mbps | Se agrandan cerca de 1,7 veces |
| Videos horizontales | 64 en 1920×1080 | Un recorte vertical a pantalla completa usa ~607 px de ancho: se agranda ~1,8 veces |
| Verticales de YouTube | `height<=1080` descartaba 720×1280 y 1080×1920 | Se bajaba 480×854. De 6 videos de baja resolución revisados, 1 tenía versión mejor; los otros 5 no |
| Corte (x264 `veryfast`, CRF 23) | SSIM 0,985 (Yolu) y 0,990 (Fritz) contra el cuadro ya escalado | Pérdida chica |
| TikTok publicado (4 clips) | Ofrece 1080p H.265 a 515–987 kbps y 540p H.264 a 347–663 kbps | Recomprime mucho |
| YouTube publicado (2 clips) | Ofrece 1080p a 1,4–4,5 Mbps según el códec | Recomprime menos |

## Cambios (CLIP-146)

1. **Descarga:** el tope de 1080p va por el lado corto (`-S res:1080`). En dos verticales de prueba, la elección pasa de
   480×854 a 720×1280 y a 1080×1920; en dos horizontales no cambia.
2. **Corte:** CRF 20 (`CORTE_CRF` lo cambia).

| Tramo de 6 s | CRF 23 (antes) | CRF 20 (ahora) | CRF 18 |
|---|---|---|---|
| Yolu, directo | 0,9848 · 5,5 Mbps · 8,3 s | 0,9890 · 8,0 Mbps · 8,9 s | 0,9911 · 10,4 Mbps · 13,1 s |
| Fritz, 1080p | 0,9903 · 4,7 Mbps · 8,1 s | 0,9924 · 6,5 Mbps · 7,8 s | 0,9935 · 8,1 Mbps · 11,5 s |

A simple vista, el cambio de CRF casi no se nota en el directo de Yolu; sirve sobre todo para entregar a las plataformas
un archivo con menos pérdida antes de que lo recompriman. Ninguno de los dos cambios recupera detalle que la fuente no tiene.

## Falta

- ~~Ver con un directo al aire si TikTok ofrece más calidad.~~ **Revisado el 2026-12-27** con @yordy.picn en vivo: solo
  ofrece una calidad de video (`hd`, 720×1440 declarado, 1 Mbps), que es la que ya se graba; en la práctica llegó entre
  320×640 y 640×1280, cambiando cada pocos segundos. Es un solo directo, pero apunta a que el límite está en la señal o el
  equipo de quien transmite.
- ~~Comparar el clip ya publicado con los de otras cuentas.~~ Hecho el 2026-12-27 (abajo).

## Comparación con otras cuentas (2026-12-27)

Nitidez = varianza del laplaciano en la zona central, mediana de 15 cuadros. Depende también de la escena, así que
sirve como orientación. Un clip propio y cuatro de otras cuentas de Yolu, ya guardados para el manual de edición.

| Clip | Nitidez |
|---|---|
| Propio (275.800 vistas), archivo que se subió | 146 |
| El mismo, TikTok 1080p | 154 |
| El mismo, TikTok 576p | 45 |
| Otras cuentas, 1080p o 720p (R06, R10, R11, R14) | 179 · 367 · 473 · 353 |

1. **TikTok conserva el detalle en 1080p, pero en 576p se pierde cerca de dos tercios.**
2. **No todos los clips tienen 1080p.** De 11 clips propios leídos, 5 lo ofrecen. Los 5 de menos de 600 vistas no llegaban
   a 1080p y uno de 163.900 tampoco, así que las vistas no lo explican del todo. No se sabe de qué depende.
3. **Las otras cuentas parten de una imagen más nítida.** Varias parecen usar video grabado con el celular y no el directo.

**Enfocar al agrandar no compensa.** Con 8 s de un directo de Yolu, comprimidos aquí de forma parecida a TikTok:

| Variante | Antes de comprimir | 1080p a 900 kbps | 576p a 550 kbps |
|---|---|---|---|
| Actual (bicubic) | 43 | 35 | 15 |
| Lanczos | 45 | 36 | 14 |
| Lanczos + `cas=0.4` | 53 | 39 | 15 |
| Lanczos + `cas=0.8` | 67 | 43 | 18 |

A simple vista casi no se distinguen. No se cambia el corte.

**Conclusión:** con la fuente actual no queda una mejora clara de nuestro lado. Lo que sí ayudaría es una fuente mejor: que el
cliente transmita con buena señal o que comparta el video original de su celular.

## Mejora de imagen con IA (2026-12-29)

Prueba en la PC del operador (i7-1065G7, gráfico integrado Iris Plus) con un tramo real de un directo de Yolu (640×1280 →
960×1920). La nitidez se mide en 25 cuadros iguales; el tiempo es la mediana por cuadro, solo de agrandar.

| Método | s/cuadro | Clip de 27 s (675 cuadros) | Nitidez | Tras TikTok 1080p* | Tras 576p* |
|---|---|---|---|---|---|
| Actual (bicubic) | 0,01 | segundos | 52 | 45 | 25 |
| FSRCNN x2 | 1,3 | ~15 min | 49 | 43 | 25 |
| Real-ESRGAN `animevideov3` (OpenVINO, iGPU) | 3,2 | ~36 min | 168 | 109 | 43 |
| Real-ESRGAN `general-x4v3` (OpenVINO, iGPU) | 9,5 | ~1 h 45 min | 262 | 156 | 58 |
| GFPGAN 1.4, solo caras (CPU) | 18,7 | ~3 h 30 min | 69 | 52 | 29 |
| Real-ESRGAN `x2plus` (CPU, estimado con un recorte) | ~106 | ~20 h | — | — | — |

\* Compresión simulada aquí. Sin probar: Real-ESRGAN `x4plus` (no terminó un cuadro en 75 s con Vulkan), SeedVR (pide una
tarjeta gráfica potente) y CodeFormer (licencia no comercial). No se midió en Colab.

**Decisión propuesta: no incluirlo en el flujo.** Los dos Real-ESRGAN sí se ven más nítidos, pero alisan la piel, no recuperan
detalle real y ocuparían la PC horas por directo. Queda como opción manual para un clip especial.
