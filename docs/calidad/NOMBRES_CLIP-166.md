# CLIP-166 · Nombrar solo con prueba (2026-12-29)

**Problema.** De 234 clips publicables de directos de Yolu, el nombre del título no se decía dentro del clip en 19 de 35
títulos con Jorgito, 17 de 26 con Tía Yolu y 6 de 45 con Matiwasi.

**Regla.** La dueña de la cuenta del directo se puede nombrar siempre. Los demás, con una frase del video donde se dice
su nombre o su trato ("tío", "jefa"); el código comprueba que la frase exista cerca del clip (30 s). Si el nombre se dice
en el clip pero no hay frase, se queda con aviso. Sin nada, va su papel.

**Prueba.** Seis directos ya procesados, vueltos a juzgar con la regla (el juez no responde igual dos veces, así que parte
de los cambios son de redacción, no de la regla).

| Caso | Antes | Ahora |
|---|---|---|
| Michelin (error real) | Tío Yolu presiona a Jorgito… | Tío Yolu exige a su trabajador… |
| Aire con aroma | se lo atribuía a Tío Yolu | nombra a Jorgito: Tío Yolu lo llama «¡Jorge!» y él responde |
| @tioyolula1 28/12 (2 trozos) | 7 clips | todos los nombres se conservan |
| @yordy.picn 26/12 | Jorgito en 2 títulos sin prueba | sin Jorgito; Matiwasi y Tío Yolu se quedan |
| @somos.la.1 22/12 | Tía Yolu en 5 títulos | "la jefa" en casi todos: la cuenta no tiene dueña declarada |

**Límites.** No reconoce caras ni voces: una frase puede nombrar a alguien que está al lado y no en cuadro. Los dos últimos
ajustes no se repitieron en @somos.la.1 ni en @elmatiwasi1.
