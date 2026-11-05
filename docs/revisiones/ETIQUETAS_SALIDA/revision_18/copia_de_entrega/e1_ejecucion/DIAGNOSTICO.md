# E1 — ejecución única (2026-11-01): resultado y diagnóstico

Autorización: E1 en prototype_r18, máximo 36 llamadas, 32 000 tokens de salida, 7,00 USD, una corrección por
extracción, sin reintentos del SDK. E2–E4 no autorizados. No se ajustó código ni criterios durante la ejecución.

## Arranque

1. Congelación (`congelado/`): sin llamadas al LLM. 98518 v3 y 524322 v2 descargadas en solo lectura con la
   versión esperada; todos los textos de las referencias presentes; 85 ficheros de código, arnés, evaluador y
   referencias con sha256 (`congelado/indice.json`). Credenciales de Confluence: el conector encontró
   `llm_benchmark/.env` al buscar hacia arriba (prototype_r18 no tiene `.env`).
2. Primer lanzamiento: el cliente OpenAI no encontró la clave (el arnés no importa ningún módulo que cargue un
   `.env`). Se detuvo antes de la comprobación de disponibilidad: 0 llamadas, 0 USD, sin carpeta de salida
   (`consola_arranque_sin_credenciales.txt`).
3. Por decisión del usuario, `lanzar_e1.py` carga `prototype/.env` en el entorno del proceso (sin mostrarlo) y
   ejecuta el arnés congelado sin cambios; la huella de código coincidió con la congelación.

## Resultado

Disponibilidad: `gpt-6.1-sol` (sin coste). Ronda 1 completa; **2/6 pasan**; parada por la regla «alguna
extracción de la ronda 1 no pasa»; rondas 2 y 3 (12 extracciones) no ejecutadas y registradas. **E1 no pasa.**

| Llamada | Entrada | Intento | Validación producción | Evaluación | Entrada/caché/salida/razonamiento | Coste cota | s |
|---|---|---|---|---|---|---|---|
| 1 | v6 | inicial | rechazada: «r15: exception_of apunta a r11, que es exception.» | A | 3619/0/3834/504 | 0,0564 | 31,8 |
| 2 | v6 | corrección | aceptada | **A** | 3658/3616/2849/505 | 0,0291 | 24,9 |
| 3 | v6_umbral | inicial | aceptada | **A** | 3619/0/3864/837 | 0,0567 | 33,2 |
| 4 | v6_caso_retirado | inicial | rechazada: mismo defecto r15→r11 | A | 3517/0/4124/1034 | 0,0588 | 38,3 |
| 5 | v6_caso_retirado | corrección | aceptada | **A** | 3556/3514/3644/484 | 0,0370 | 26,0 |
| 6 | v6_excepcion | inicial | aceptada | **A + B** | 3691/0/3748/516 | 0,0559 | 28,6 |
| 7 | 98518_v3 | inicial | aceptada | pasa | 1630/0/574/0 | 0,0139 | 4,7 |
| 8 | 524322_v2 | inicial | aceptada | pasa | 1920/0/1121/157 | 0,0208 | 9,9 |

Gasto: 8 llamadas, **0,3287 USD** (cota: entrada sin caché a 5,00 USD/M); latencia de llamadas 197 s. Ninguna
respuesta incompleta; modelo y esfuerzo devueltos = los fijados. La evaluación de los intentos iniciales se
reconstruyó después, sin red, con las funciones de producción (`diagnostico_e1.py`, `diagnostico_salida.txt`);
el resultado oficial es el de `rep1_*.json`.

Comprobaciones superadas en las cuatro entradas v6: sin omisiones, sin reglas inventadas, tipos, afirmaciones de
conjunto (miembros incluidos y excluidos), valor del umbral (10 horas en la variante), caso retirado ausente, y
la excepción añadida en la variante (`r32` exception de la regla de estados sin cálculo, con `applies_when`
RESOLVED).

## Diagnóstico (sin cambios propuestos todavía)

**A — «Si ambos tiempos son iguales» no es exception (4/4 entradas v6, idéntico en las 6 respuestas v6).**
El modelo agrupa `b8.i3.u1` («…incumple el SLA cuando el tiempo transcurrido es estrictamente mayor…») y
`b8.i3.u2` («Si ambos tiempos son iguales, todavía no existe incumplimiento.») en una sola obligation. El
significado se conserva (la igualdad no cumple «estrictamente mayor»; la frase no excluye nada que la regla
incluya): es una aclaración del límite, no una excepción. La referencia exigía `kind=exception`: **defecto de la
referencia** (sobreespecificación escrita por mí), no del modelo. Una referencia de significado debería exigir que
esa frase esté en una regla normativa junto a la desigualdad estricta, o como excepción de ella.

**B — `applies_when` vacío en r20 (solo v6_excepcion).** «Fechas necesarias. Para un caso abierto (OPEN o
IN_PROGRESS) … Para un caso cerrado (CLOSED) …» se extrajo como una obligation con dos condiciones en el texto
pero sin citarlas en `applies_when`; en las otras cinco respuestas v6 sí las cita. **Defecto del modelo**
(inconsistencia entre repeticiones/variantes del contrato de aplicabilidad). El texto completo de la regla sí
llega a la comprobación por regla, así que el efecto en E2 no está medido.

**Corrección:** 2/6 necesitaron la corrección, ambas por el mismo defecto estructural (r15 exception_of a r11, a
su vez exception); se corrigió quitando r11 de los objetivos, no reclasificando r11. Solo recibió errores de
`validate_extraction`.

**Observación no cubierta por las referencias:** r11 («Para casos abiertos … se calcula desde la fecha de
creación hasta la fecha y hora actual») se clasifica como exception de r10 en lugar de como regla de cálculo
condicionada. Ninguna referencia lo comprueba: es una laguna de las referencias, no un fallo medido.

Contrafactual (no es un resultado): aun con A corregido en la referencia, la ronda 1 quedaría 5/6 por B y E1
tampoco pasaría.
