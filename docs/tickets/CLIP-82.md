# CLIP-82 · Aviso de momento repetido en la revisión

> Ticket suelto, OK del operador el 2026-12-02. Junto con CLIP-92 en el PR `feat/clip-92-82`.

## Qué hace

Al abrir la Revisión de una sesión, cada clip se compara con los clips **aprobados o editados del mismo cliente en
los últimos 21 días** (`correcciones.jsonl`; manda la última decisión de cada clip). Si se parece mucho, la tarjeta
muestra **"Momento repetido · Parecido a «título» (aprobado el …, NN %)"** con enlace a esa revisión. Es solo un
aviso: no descarta nada.

## Cómo compara (`legacy/investigacion/repetidos.py`)

- Texto de cada clip = **tema** (líneas 1 y 2 + "lo que está en juego" según el juez) ×3 + lo que se dice en su rango
  (transcripción del chunk). El tema pesa más porque la transcripción de 45 s trae ruido (Franco habla de varias cosas).
- TF-IDF + coseno, sin librerías externas: lo que aparece en todos los clips del cliente ("franco", "vidal", "ate")
  pesa poco.
- Umbral **0,14**, máximo 2 parecidos por clip.

## Calibración con la tanda real de Franco (21-11, 19 aprobados)

| Variante | Avisa en los 10 repetidos | Clips con aviso falso |
|---|---|---|
| Solo transcripción del rango | 10/10 | 15 |
| Solo título + en juego | 10/10 | 10 |
| **Tema ×3 + transcripción, umbral 0,14** | **10/10** | **0** |

Los 8 de "35 millones en fiestas" se marcan entre sí (0,15–0,41) y los 2 "recibió Ate con 80 millones de deuda" entre
sí (0,47); los 9 de temas distintos no. En las sesiones reales completas aparece 1 aviso dudoso ("promete cambiar las
pistas" ~ "compara su gestión", 0,15): aceptable para un aviso.

## CLIP-92 (mismo PR)

Tras **Detener**, la cuenta queda "detenida por ti" (`<stream_data>/_directos_pausas.json`) y el vigilante no la vuelve
a grabar hasta que un chequeo dice "no en vivo" (el live terminó) o pasan `DIRECTOS_PAUSA_MAX_H` = 12 h. "Grabar
ahora" quita la pausa.
