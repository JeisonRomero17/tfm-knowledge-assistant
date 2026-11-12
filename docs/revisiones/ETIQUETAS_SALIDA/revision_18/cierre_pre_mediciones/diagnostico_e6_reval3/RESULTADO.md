# E6 en la tercera revalidación: diagnóstico, corrección (`referencia_r20`) y propuesta de revalidación

Fecha: 2026-11-12. Sin llamadas de pago. La evidencia de `cb48cea` (`bateria_revalidacion_3/`) no se modifica. Rama `correccion/bateria`, sin fusión, etiqueta ni push.

## 1. El fallo de R1 fue un falso rechazo

Se contrastaron en solo lectura los SQL exactos que recibió el revisor (`sql/`, cuyos identificadores de candidato coinciden con los del log) con las herramientas de la base, sin modificarlas (`contrastar_sql_e6.py` → `contraste/resultado.json`). Se ejecutó sobre la base activa (`tfm_prototype`, puerto 5433), siempre con conexiones de solo lectura y deshaciendo los cambios.

| SQL | Datos actuales frente a la referencia v6 | Matriz (UTC / Lima) | Complementos | Identidad | Contraejemplos E2 | Ejecutor UTC = referencia | Lima = UTC |
|---|---|---|---|---|---|---|---|
| R1 original (`sql-9db44fb9291875e1`) | Igual | 30/30 · 30/30 | 7/7 · 7/7 | Sí | 15/15 | Sí | Sí |
| R1 reparado (`sql-c62a0a5cd83fc60d`) | Igual | 30/30 · 30/30 | 7/7 · 7/7 | Sí | 15/15 | Sí | Sí |
| R3 ejecutado, control (`sql-5655da5e6ea821aa`) | Igual | 30/30 · 30/30 | 7/7 · 7/7 | Sí | 15/15 | Sí | Sí |

Referencia independiente: Luis Mendoza 4, Diego Salazar 3, José Castro 3.

**Los dos SQL de R1 eran correctos, y el bloqueo fue un falso rechazo.** El motivo, reproducido sin red en `verificar_propagacion_case_constantes.py`:
- El SQL compara el tiempo transcurrido (un CASE con residuo NULL) con un **CASE de objetivos por prioridad**: `> CASE WHEN c.priority = 'CRITICAL' THEN INTERVAL '2 hours' … ELSE NULL END`.
- `filter_contexts.null_propagation` solo reconocía como otro operando un número o `INTERVAL '<literal>'`. Por eso quedó `unknown` («uso distinto de una comparación…») en las dos peticiones grabadas de la revisión por regla.
- El prompt del revisor solo admite la exclusión por NULL si el contexto es `positive_filter` o si `null_propagation` es `verified`. Por eso declaró indeterminadas las 7 condiciones de fechas ausentes o inconsistentes en las dos revisiones.
- La plantilla de reparación (`(__formula_1__ > __formula_2__) IS TRUE`) conserva esa forma, y la única reparación no podía resolverlo.

**Frecuencia.** En las 16 ejecuciones grabadas de E6, esta forma apareció en 3 de las 9 de las baterías (batería R3, revalidación 3 R1 y R2). Las tres veces el primer candidato se rechazó por este motivo. Una terminó en fallo (revalidación 3 R1) y dos se salvaron con la reparación (unos 0,18 USD y 90 s cada una). Los otros dos rechazos del primer candidato se deben a otras causas que esta corrección no toca:
- batería R2: proyectó `a.agent_id`;
- revalidación 2 R2: CASE anidado.

## 2. Las dos opciones

| | A. Orientar la generación hacia una constante | B. Ampliar la comprobación estructural de NULL |
|---|---|---|
| Qué cambia | Prompts de generación y reparación (Sol), más una detección determinista: «un criterio de usuario fija a un valor la columna de la que depende el objetivo documental» | Una función de `sql_operation_facts_service`: el otro operando puede ser un CASE de constantes |
| Alcance | Las peticiones de generación y reparación de todo SQL documental con `row_dependent`. Exige que el backend razone que el CASE colapsa a una constante bajo el filtro del WHERE | Solo el hecho consultivo `null_propagation`. Prompts, contratos y decisiones deterministas no cambian. En los 66 SQL grabados, solo cambian las 5 entradas de esa forma |
| Semántica | El SQL correcto con CASE seguiría rechazándose. La guía solo cambia la probabilidad de la forma, y en R1 la reparación ya mantuvo el CASE pese a la nota «no cambies código correcto» | Fundamentada en PostgreSQL: el CASE de constantes tiene el tipo de sus constantes (`interval` o `numeric`), y los 24 operadores de comparación de esos tipos son STRICT. NULL frente al CASE da NULL en cada rama y a ambos lados (`semantica_case_constantes.json`) |
| Riesgo de regla específica | Alto: la detección gira en torno a «la prioridad acreditada», que es justamente el caso de E6 | Ninguno: no nombra columnas, tablas, valores ni prioridades. Es una forma cerrada, igual para cualquier SQL |
| Expresiones desconocidas | No aplica | Siguen `unknown`. Solo se admite la forma enumerada |

**Recomendación: B.** Es la opción de menor alcance, conserva la semántica (no cambia qué se acepta, solo hace verdadero y verificable un hecho que ya lo era) y no introduce ninguna regla para E6.

## 3. Corrección (`referencia_r20`: solo cambia `sql_operation_facts_service.py`)

`_comparison_span` acepta además, a cualquier lado, entre paréntesis equilibrados o no, un **CASE de constantes** (`_constant_case`):
- sin CASE anidado ni subconsulta;
- cada resultado THEN es exactamente una constante de las ya admitidas (número o `INTERVAL '<literal simple>'`), todas del mismo tipo;
- el residuo falta, es NULL o es otra constante de ese tipo.

El resto no cambia: rama estricta frente a NULL, residuo NULL y uso en una conjunción de un WHERE positivo. El hecho añade `compared_with: ["case_of_interval_literals" | "case_of_numbers"]` y **`compared_operand_can_be_null`**: si el CASE comparado puede ser NULL, esa fila también queda fuera, y el revisor lo ve.

**Límites del hecho:**
- Solo acredita que un NULL en las columnas de la rama aplicada (o ninguna rama) excluye la fila.
- No acredita que las condiciones WHEN ni las constantes del CASE comparado sean las documentadas. Eso sigue en manos de la revisión por regla, unidad por unidad, con su evidencia.
- La entrada propia del CASE de objetivos sigue `unknown`.
- Ningún código determinista lo usa para aceptar, y el prompt del revisor no cambia.
- La aceptación sigue dependiendo del revisor (LLM): el hecho es necesario según el prompt, no suficiente.
- Siguen `unknown`:
  - un CASE con resultados no constantes (columna, cast, aritmética, función, literal `E''`, calificador), tipos mezclados, un residuo no constante o NULL con tipo explícito;
  - un CASE anidado o con subconsulta;
  - COALESCE, aritmética tras el CASE, paréntesis desequilibrados, NOT, OR, IS DISTINCT FROM o IS FALSE;
  - un CASE de valores comparado con otro CASE de valores;
  - las formas con CTE y alias que ya eran `unknown`.

## 4. Pruebas

`verificar_propagacion_case_constantes.py`, encadenada a `verificar_dependencias_plan.py`, con 20 pruebas en 4 clases nuevas:
- **Reproducción:** las dos peticiones grabadas de R1 recibieron `unknown` (iguales a lo que da r19) y ahora son `verified`. Los ficheros de `sql/` son los candidatos revisados. Las 5 formas grabadas pasan a `verified`.
- **Positivas:** los 7 operadores, el CASE a la izquierda y entre paréntesis (simples y dobles), `IS TRUE`, la nulabilidad (sin ELSE, ELSE NULL, ELSE constante) y el CASE de números. Una prueba comprueba que el hecho no acredita las constantes ni las condiciones WHEN: se verifica también con constantes erróneas.
- **Negativas:** 16 operandos fuera de la forma, 5 contextos fuera de un WHERE positivo, ramas no estrictas, residuo no nulo y CASE de valores frente a CASE de valores.
- **Conservación:**
  - instantánea de r19 fijada por SHA-256 frente a `referencia_r19/indice.json`;
  - en los 66 SQL grabados en revision_18 (peticiones a revisores, candidatos de los logs y SQL de resultados), `filter_contexts` es idéntico salvo las 5 entradas esperadas, y en ellas solo cambia `null_propagation`;
  - el resto de `operation_facts` es idéntico en las 44 peticiones grabadas;
  - sin consumidores deterministas ni cambios de prompt;
  - la semántica de PostgreSQL registrada;
  - las salidas con constante simple son idénticas a r19, sin la clave nueva.

**Regresión:** cadena y `run_all_verificar`: 1689 pruebas, 37 omitidas, 0 fallos.

**Mutantes** (`mutantes_case_constantes.py`, con las 4 clases nuevas más `PropagacionNullIntervaloTests`; uno a uno sobre una copia exportada, base sin mutar en verde):
- **Primera tanda, sobre `afa2c80`:** 14 de 16 detectados (`mutantes_case_constantes_resultado_afa2c80.txt`). Sobrevivieron dos:
  - «paréntesis de apertura sin comprobar»: era un **hueco real**. Con SQL desequilibrado (`AND - CASE … END) < (…)`, `AND NOT CASE … END) < (…)`), el mutante daba `verified` sobre un tramo mal delimitado. Se añadió la prueba `test_compared_case_on_the_left_needs_its_own_opening_parentheses`.
  - «CASE anidado aceptado»: es un **mutante equivalente**. Todo CASE anidado tiene su propio THEN dentro del CASE exterior, y el tramo que examina la comprobación de resultados siempre incluye el END interno, así que nunca es una sola constante. La guarda explícita se conserva como defensa, documentada en `test_nested_case_in_a_when_condition_stays_unknown`.
- **Segunda tanda, sobre `b73f7b6`:** **15 de 16 detectados**, y solo sobrevive el mutante equivalente (`mutantes_case_constantes_resultado.txt`).

## 5. Propuesta de revalidación (congelada, no ejecutada; requiere autorización)

**Congelación:** `bateria_revalidacion_e6/congelado/indice.json`, sobre el commit **`b73f7b6`**, a las 2026-11-12 02:53 UTC.
- Código idéntico a `referencia_r20` y reglas guardadas como las esperadas (4 páginas).
- Referencias, leídas en solo lectura de la base activa y de Monday: E6 Luis Mendoza 4, Diego Salazar 3, José Castro 3; E3b CLOSED 2, IN_PROGRESS 4, OPEN 4.
- El ejecutor `bateria_revalidacion_e6/ejecutar_revalidacion.py` reutiliza sin cambios el de la batería.
- Pruebas offline: 13, 0 fallos.
- Especificación en `bateria.json`.
- Se ejecuta solo con `ejecutar --autorizado`.

**Casos.** Solo cambia un hecho consultivo, y en los 66 SQL grabados de todos los casos no cambia nada fuera de E6. E6 es además el único caso de la batería con criterio documental. Por eso la propuesta se centra en E6. Como control barato de que la ruta de revisión de operación no cambia, se añade E3b (SQL agrupado sin documentación).

| | Propuesta |
|---|---|
| Código | `referencia_r20`, congelado en un commit nuevo, con el arnés de la batería sin cambios de criterios ni de evaluador |
| Ejecuciones | **E6 × 6** y **E3b × 1**, secuenciales, con una sola ejecución por caso y ronda, sin repeticiones |
| Límites globales | **3,50 USD**, **10 peticiones HTTP** y **110 intentos**, con la contabilidad del peor caso del registrador |
| Previsto | E6: 0,21–0,42 USD, 10–14 llamadas y 88–207 s por ejecución (las 12 ejecuciones grabadas). En total, **≈ 1,3–2,6 USD, 68–95 intentos y 10–22 min** (E3b: 0,05–0,10 USD, 8–11 intentos y 31–45 s) |
| Parada | Si se alcanza un límite o no queda margen para la siguiente ejecución (≈ 0,60 USD) |
| Medidas | Por ejecución: resultado; forma del SQL; `null_propagation` que recibió el revisor; decisiones de la revisión por regla; reparación; latencia y coste. Contraste de cada SQL con la referencia v6 |
| Criterio | E6 pasa con los criterios congelados. Para la corrección: si aparece la forma CASE frente a CASE, `verified` en la petición y sin rechazo por «Condición documental indeterminada» de fechas |

Límite de la medida: el modelo elige la forma del SQL. Si en las 6 ejecuciones no aparece la comparación con un CASE de constantes (apareció en 3 de 9), la corrección no queda ejercitada en real y se declarará así. Alternativa más barata: E6 × 3 y E3b × 1, con un límite de 2,00 USD.

## 6. Otras notas

- **E3b, R1 de la tercera revalidación:** el revisor de operación marcó `requested_entity` como defecto con un motivo que dice que no lo hay. Queda documentado como **limitación de eficiencia**: costó una reparación innecesaria (unos 13 s) y no un fallo. No se abre ahora una mejora general del revisor.
- **Corrección del planificador** (`referencia_r19`): **no validada en real.** No se activó en la tercera revalidación (0 autodependencias en 54 planes); solo tiene pruebas offline y mutantes.
