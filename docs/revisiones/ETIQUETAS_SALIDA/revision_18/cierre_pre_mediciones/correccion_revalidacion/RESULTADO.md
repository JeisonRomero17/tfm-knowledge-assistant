# Corrección de P1 y P7 de la revalidación (`referencia_r17`)

Fecha: 2026-11-11. Rama `correccion/bateria`. Sin llamadas de pago ni ejecución automática. La evidencia de `d951e72` (`bateria_revalidacion/salida/` y `consola.txt`) no se modificó; en esa carpeta solo se corrigió el recuento de `RESULTADO.md`.

## P1: el revisor del estado del análisis

**Causa:** el contrato de `AnalysisStateReview` tenía `valid` y `errors: list[str]` en texto libre, y nada más para las comprobaciones. El prompt ya decía «No incluyas observaciones que afirmen que un criterio es correcto o que no existe error sobre él». Aun así, el modelo escribió en `errors` una comprobación superada («… no hay error de selección en este criterio») y puso `valid=false`.

**Corrección del contrato:** es la misma estructura que en el revisor de la operación.

| Elemento | Antes | Ahora |
|---|---|---|
| Comprobaciones | Sin sitio | `criterion_checks`, **primero**: una por key de cada ámbito ejecutado, con `status` `satisfied` o `defect` y su motivo |
| Defectos | `errors`, texto libre | `defects` tipificados: `scope_id`, `key` (null si falta una restricción), `fragment` literal de la pregunta y `reason` |
| `errors` | Lo escribía el modelo | Fuera del esquema del modelo. El backend lo construye a partir de `defects`, con el mismo formato que recibe la corrección única |
| Objeciones heredadas (`SameSelectionStateReview`) | `error_index` en `errors` | `error_index` en `defects`; el orden de `errors` coincide |

**Coherencia tipada, sin leer el texto:**
- un defecto sobre una key que la propia revisión declaró `satisfied` es una *revisión contradictoria* y **bloquea**;
- una comprobación `defect` sin su defecto sigue contando como defecto;
- `valid=false` sin ningún defecto y con todas las comprobaciones satisfactorias también es contradictorio y bloquea;
- `valid=true` con un defecto bloquea, como antes.

Una salida antigua con `errors` sigue bloqueando: **no se descarta ningún error por su texto**.

**Otros contratos de revisión con el mismo patrón** (`valid` con errores de texto libre): solo quedaba este. El de la operación ya se corrigió. Los demás no exponen un campo así: la revisión de criterios SQL usa `covered` por key, la de reglas documentales una decisión por regla, y la de predicados documentales, la de alcance, la de aclaración libre y la de composición de la población son tipadas. Una prueba lo comprueba sobre sus esquemas.

## P7: citas del plan de salida

**Causa:** el modelo copiaba la cita de cada campo. Citó «con su estado» cuando la pregunta dice «… con su número y su estado». La validación literal, que se conserva, la rechazó sin corrección.

**Corrección sin llamadas adicionales:**
- El plan recibe `question_words`, la pregunta numerada palabra a palabra.
- Cada campo señala su tramo (`request_span`: primera y última palabra) en lugar de copiar el texto.
- El backend reconstruye `request_quote` con el **texto exacto** de ese tramo; el modelo ya no rellena `request_quote`.

Es el mismo enfoque que las referencias `sql_lines` de los revisores de SQL. Una paráfrasis no se puede producir. Un tramo no válido (fuera de rango, invertido o negativo) deja la cita vacía, y la validación literal lo rechaza como antes. La generación del SQL recibe la cita, no el tramo, así que sus peticiones son idénticas a las grabadas.

**Alternativa no adoptada:** una corrección con LLM ante una cita no literal. Habría añadido una llamada a `gpt-5.4-mini` (unos 0,002 USD y unos 3 s) solo cuando falla una cita. No hizo falta.

## Pruebas

| Comprobación | Resultado |
|---|---|
| `verificar_revalidacion_fallos.py` (nueva hoja de la cadena): P1 y P7 reproducidos con las salidas reales de `d951e72`, más pruebas negativas, de conservación y de contratos | **20 pruebas, 0 fallos** |
| Cadena encadenada y `run_all_verificar` | **1629 pruebas, 37 omitidas, 0 fallos** |
| Mutantes de P1 y P7 (`correccion_bateria/mutantes_revalidacion.py`, secuencial, con control de memoria) | **15 de 15 detectados**, sobre `a4ad640` (`correccion_bateria/mutantes_revalidacion_resultado.txt`) |
| Arneses: segunda revalidación, HTTP, E3b y medición | 32, 23, 9 y 6, sin fallos |

**Reproducción:**
- La revisión grabada de P1 sigue bloqueando.
- La cita grabada de P7 («con su estado») sigue rechazándose.

**Pruebas negativas:**
- Bloquean un defecto real (con key y fragmento), una restricción ausente, una comprobación `defect` sin su defecto, `valid=true` con un defecto y las dos contradicciones tipadas.
- Bloquean los tramos fuera de rango, invertidos o negativos.
- Se aceptan solo las comprobaciones satisfactorias sin defectos y los tramos válidos, cuyo texto es exactamente el de la pregunta.

**Conservación:**
- Todas las salidas reales del plan de salida de la batería (más de 30) conservan su cita.
- Todas las revisiones del estado grabadas (más de 40) producen los mismos errores.
- Ningún contrato de revisión expone `errors` al modelo.

**Ajuste de una prueba existente:** `verificar_reglas_automaticas.py` exige la petición grabada del plan de salida de E3b con **exactamente** el párrafo añadido al prompt y el campo `question_words`, y nada más.

## Límites

- **Sin validación real.** Que el modelo rellene `criterion_checks` y `defects` en lugar de mezclar comprobaciones y defectos, y que señale tramos correctos, solo se ve con el LLM.
- **Una revisión contradictoria sigue bloqueando.** Es deliberado: no se aprueba frente a un defecto declarado.
- **Un tramo mal elegido**, por ejemplo que cubra solo texto de selección, no se convierte en paráfrasis, pero puede hacer que el campo se retire o que la cita no respalde lo que el usuario pidió. Lo revisan las reglas existentes y el revisor de la operación.

## Congelación y presupuesto

- **Segunda revalidación:** `bateria_revalidacion_2/congelado/indice.json` sobre `2ea8102`, registrada en `460553e`. El backend es igual a `referencia_r17`, con 21 ficheros de arnés. Referencias, plan y reglas son iguales a los de la batería ejecutada.
- **Mismos casos, criterios, rondas y límites:** 17 casos, 3 rondas; 5,50 USD, 75 peticiones y 600 intentos en total; 3,00 USD y 200 intentos por ronda.
- **Coste previsto:** unos 3,3–3,6 USD (la batería completa costó 3,30 USD).
- **Requisito previo:** saldo suficiente en la cuenta de OpenAI. Sin saldo, el registrador contabiliza cada 429 por su peor caso (0,60 USD) y detiene la ronda. Se recomienda un saldo de al menos 6 USD para cubrir el límite global.
