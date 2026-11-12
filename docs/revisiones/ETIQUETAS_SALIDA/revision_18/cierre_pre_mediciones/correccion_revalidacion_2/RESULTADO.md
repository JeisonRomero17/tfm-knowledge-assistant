# Corrección de P1, P8 y P6 de la segunda revalidación (`referencia_r18`)

Fecha: 2026-11-11/12. Rama `correccion/bateria`. Sin llamadas de pago ni ejecución. La evidencia de `7e65b18` (`bateria_revalidacion_2/`) no se modificó. Las preguntas, las referencias y los criterios de evaluación no cambian.

## P1: el revisor del estado recibe el periodo ya acreditado

**Causa (R2):** el revisor marcó «Creados hoy» (`date_scope`) como `defect` porque, según él, el periodo es salida y no selección. Lo declaró de forma coherente con el contrato tipado; fue un error de juicio.

**Corrección:**
- `review_analysis_state` añade a la petición del revisor `accredited_temporal_criteria`, **solo si existe**: por ámbito y key, el periodo, la cita del valor, la `evidence_quote` y la **procedencia**. Esta es `current_question` cuando la pregunta lo contiene literalmente, o `stored_selection` cuando un seguimiento conserva un periodo ya acreditado.
- Se calcula con las mismas funciones que acreditan el periodo para el SQL (`accredited_temporal_bound`, `accredited_bound_for_request`): solo criterios `origin=user`, no `population`, con el mismo periodo en el statement y en una cita literal de la pregunta.
- Una nota indica que ese periodo es selección (qué registros pertenecen) y que el revisor **debe comprobar igualmente** que corresponde a la petición.
- **Un defecto declarado sigue bloqueando:** la revisión grabada de R2 sigue rechazando.
- Las peticiones sin periodo acreditado (P8, de estado actual, y todos los casos sin periodo) se envían exactamente igual que antes.

## P8: retirar el periodo frente a eliminar el criterio

**Causa (R3):** la corrección de D10 eliminó la key `status` («Casos abiertos hoy.», cita «están abiertos hoy») en lugar de quitar solo «hoy». El revisor detectó bien que faltaba «abiertos».

**Corrección:**
- `period_only_keys` clasifica cada key en conflicto por su cita.
  - *Solo periodo:* la cita no contiene nada más («hoy»). Se omite si es nueva y se retira si es heredada, como antes.
  - *Mixta:* la cita contiene otro criterio («están abiertos hoy»). El mensaje indica, por key: «consérvalas con `action=set`, quita solo «hoy» de su statement y cita en `evidence_quote` el criterio que expresan. No las elimines ni las omitas».
- **Guarda determinista:** si la corrección elimina una key mixta, el paso se detiene **antes de la revisión** («La corrección eliminó status, que contenía otro criterio…»), sin depender del revisor.
- La omisión de keys nuevas solo se aplica a las de solo periodo; un `remove` de una key mixta no se trata como omisión.
- Si la key se conserva pero sigue con el periodo, D10 vuelve a rechazarla.

## P6: una única corrección del planificador

**Causa (R1 y R3):** tras la respuesta fijada, el planificador declaró `step_1` dependiente de sí mismo, aunque el contexto ya no tenía ningún `step_id` de turnos previos.

**Corrección (`correct_plan_identity`, junto a la corrección de fragmentos y con el mismo patrón):**
- **Se detecta** con la misma normalización del orquestador (`_normalize_plan_identity`). **Un plan válido no hace ninguna llamada.**
- **La corrección** recibe los mismos mensajes del planificador, su plan y el error, en **una sola llamada**.
- **Solo se acepta** si cambia exclusivamente `step_id` y `depends_on`. Si cambia herramientas, dominios, consultas, fragmentos, filtros, estado o pregunta resuelta, o añade o quita pasos, **se descarta** y se devuelve el plan original.
- **El backend nunca elimina dependencias.** El orquestador vuelve a validar el plan devuelto y, si sigue siendo inválido, detiene el flujo como antes (`plan_validation_error`).
- Registro: `[PLANNER IDENTITY CORRECTION]`, con el error, el resultado (`corrected`, `still_invalid` o `rejected_other_changes`) y las dependencias.

**Impacto máximo, para revisar antes de ejecutar:**

| | Valor |
|---|---|
| Llamadas adicionales | **Como máximo 1 por petición**, y solo si el plan tiene un error de identidad o de dependencias |
| Modelo | `gpt-5.4-mini` (el planificador, fijo) |
| Coste real por corrección | Unos 0,0015–0,003 USD: una petición del planificador (unos 7.400 tokens de entrada, casi todos en caché) más unos 200 de salida |
| Latencia por corrección | Unos 2–3 s (lo que tarda una llamada del planificador) |
| Reserva del registrador | 0,60 USD por intento (su peor caso contable), igual que cualquier llamada del planificador |
| Frecuencia observada | Autodependencias en 3 de 17 planes de respuesta fijada: batería 1 de 7, primera revalidación 0 de 3, segunda revalidación 2 de 7 |
| Efecto esperado en la batería | 2–4 llamadas más: unos 0,01 USD reales y unos 10 s en total |
| Cota teórica | Una por petición HTTP: ≤ 75 llamadas, ≤ 0,23 USD reales y ≤ 4 min. Los intentos seguirían por debajo de 600 (354 + 75) |

## P7: «número» asociado a `status` (R2)

**Hecho:** el plan de salida de R2 P7 citó literalmente «número» (palabra 11), pero lo asoció a `public.invoices.status`. El segundo campo («número y su estado.») también apunta a `status`, e `invoice_number` no aparece en el plan.

**Una cita literal no acredita la columna.** El tramo garantiza que el texto es del usuario, no que corresponda a esa columna.

**¿Interviene en decisiones? Sí; no es solo una anotación.** Con la evidencia de R2:

| Uso del plan de salida | En R2 P7 |
|---|---|
| Petición de la generación (`requested_output`) | Lo recibió con la asociación errónea. El generador proyectó `invoice_number, status`, siguiendo la pregunta |
| Elección de la vía (estructurada o SQL completo) | Las columnas eran de la entidad base: vía estructurada, sin efecto |
| Retirada de campos sin texto propio | Retiró un campo de 9 columnas citado solo con texto de selección; no afectó a número ni a estado |
| `removable_output_columns` (solo en reparación) | No hubo reparación |
| Revisor de la operación | **No recibe el plan**: compara con la pregunta. Declaró `output_fields: satisfied` con el contrato nuevo |

Aquí no alteró el resultado: el generador y el revisor se guiaron por la pregunta. Pero una asociación errónea podría inducir a la generación a omitir un campo, o dar lugar a una retirada en una reparación. En ese caso la salvaguarda es el revisor de la operación, que compara con la pregunta. **No se amplía el alcance.** Queda documentado como límite, con una prueba que fija el hecho.

## Pruebas

| Comprobación | Resultado |
|---|---|
| `verificar_revalidacion2_fallos.py` (nueva hoja): los cuatro fallos reproducidos con las salidas de `7e65b18`, más pruebas negativas, de conservación y de la asociación de P7 | **24 pruebas, 0 fallos** |
| Cadena encadenada y `run_all_verificar` | **1653 pruebas, 37 omitidas, 0 fallos** |
| Mutantes (`correccion_bateria/mutantes_revalidacion2.py`, secuencial, con control de memoria) | Primera tanda sobre `50db832`: 15 de 17 (`mutantes_revalidacion2_resultado.txt`). Sobrevivieron la procedencia `stored_selection` y un `remove` de una key mixta; ahora hay pruebas para ambos. **Tanda final sobre `874d910`: 17 de 17 detectados** (`mutantes_revalidacion2_resultado_final.txt`) |
| Arneses: tercera revalidación, HTTP, E3b y medición | 32, 23, 9 y 6, sin fallos |

**Reproducción:**
- **P1:** la revisión grabada sigue bloqueando, pero ahora recibe `date_scope` con `period=current_day` y `basis=current_question`.
- **P8:** la corrección grabada se detiene antes de la revisión por la guarda.
- **P6:** los dos planes grabados siguen siendo inválidos.

**Pruebas negativas:**
- **P1:** un periodo no acreditado (criterio documental o con otro periodo) no se declara.
- **P8:**
  - conservar la key mixta con «hoy» se rechaza;
  - una key de solo periodo se sigue omitiendo;
  - una corrección que conserva «abiertos» sin el periodo pasa.
- **P6:**
  - una corrección que sigue inválida la detiene el orquestador;
  - una que cambia la consulta, el fragmento o la pregunta resuelta, o que añade o quita pasos, se descarta;
  - una vacía conserva el original;
  - nunca hay más de una llamada;
  - integrada en `plan_with_metadata`, es exactamente una llamada más.

**Conservación:**
- Ninguno de los más de 50 planes válidos grabados hace la llamada de corrección.
- Las peticiones al revisor sin periodo acreditado son idénticas a las grabadas.
- La key `date_scope` de las ejecuciones reales sigue clasificada como solo periodo.

## ¿Elimina información necesaria la corrección de dependencias?

**Conservar los demás campos y obtener un plan estructuralmente válido no garantiza por sí solo que las dependencias sean suficientes.** Lo que sí se puede afirmar:

1. **Una referencia inválida no transporta información.** El ejecutor solo entrega a un paso los resultados de pasos **anteriores y ya ejecutados de ese mismo plan** (`dependency_context`). Una autodependencia, una dependencia de un paso inexistente o una de un paso posterior nunca pueden entregar un resultado. Además, el plan que las contiene no llega a ejecutarse: se rechaza. Retirarlas no quita nada que la ejecución pudiera recibir.
2. **El contexto conversacional no viaja por `depends_on`.** El análisis vigente, los criterios heredados y la evidencia documental guardada se incorporan al paso en la preparación. La prueba con R2 P3b lo muestra: el seguimiento conserva el periodo heredado sin ninguna dependencia.
3. **Las necesidades documentales tienen su propia guarda.** Un criterio `origin=documentation` exige una dependencia `rag_search` o evidencia guardada; si falta, la preparación lo rechaza sin ejecutar SQL.

**Hueco detectado al revisar esta pregunta.** La guarda actual (`identity_only_change`) admite cualquier cambio de `depends_on`. Una corrección podría quitar también una dependencia **válida**: se comprobó offline con un plan en el que `step_2` (SQL) depende de `step_1` (RAG) y además de sí mismo. La corrección que deja `depends_on=[]` se acepta y es estructuralmente válida. En ese ejemplo, la guarda documental del punto 3 lo detendría, pero en general no hay garantía.

**Propuesta antes de ejecutar (no implementada; requiere congelar de nuevo):** exigir que la corrección **conserve exactamente las dependencias válidas** del plan original, emparejando los pasos por posición, porque la corrección también puede renombrar identificadores, y que solo retire las referencias inválidas. Así, la única información que puede desaparecer es la que, por el punto 1, nunca podía entregarse.

**Lo que ni siquiera esa guarda garantiza:** que una referencia inválida no fuera la señal de un **paso que falta** (por ejemplo, una recuperación documental olvidada). La corrección no puede añadir pasos. En ese caso, el plan corregido se ejecuta sin ese paso, y solo lo detienen las guardas posteriores: la documental del punto 3, la del periodo perdido y las revisiones de SQL. Fuera de ellas no hay garantía. Si se prefiere la máxima prudencia, la alternativa es aceptar la corrección solo cuando el plan tenga un único paso; ahí no puede faltar una dependencia entre pasos.

## Guarda de dependencias válidas (`referencia_r19`, 2026-11-12)

Cierra el hueco descrito en la sección anterior. La corrección del planificador queda así:

| Regla | Comportamiento |
|---|---|
| Errores corregibles | **Solo autodependencias**, sin ningún otro problema de identidad (`correctable_identity_error`) |
| Referencias a pasos inexistentes o posteriores | **Siguen bloqueando sin llamada** (`not_correctable`): pueden indicar un paso omitido o un orden incorrecto |
| Identificadores vacíos o repetidos en el plan original | Bloquean sin llamada: la correspondencia entre pasos no sería inequívoca |
| Contenido y orden de los pasos | Iguales (`identity_only_change`): no se añaden, quitan ni reordenan pasos |
| Dependencias válidas | **Se conservan exactamente**, verificadas por el **paso al que apuntan** (posición), aunque cambien los identificadores. No se pueden quitar, añadir ni redirigir (`preserves_valid_dependencies`) |
| Identificadores de la corrección | Únicos y no vacíos. Cada dependencia nombra exactamente un paso anterior; si no, se rechaza (`rejected_dependencies`) |
| Resultado | Solo se retiran autodependencias. Si la corrección no cumple todo lo anterior, se devuelve el plan original y el orquestador lo bloquea |

Por qué así se conserva la información: una autodependencia nunca puede entregar un resultado, porque un paso no recibe el suyo. Todas las demás dependencias del plan original llegan intactas al plan corregido, y por eso no se pierde ningún resultado que la ejecución pudiera entregar.

**Lo que esta guarda no acredita:** que el plan tenga toda la información necesaria. Un plan de un único paso tampoco lo demuestra. Siguen actuando las guardas posteriores, sin cambios:
- la de evidencia documental (`bind_analysis_criteria`): un criterio documental sin `rag_search` ni evidencia guardada se rechaza, y la prueba lo comprueba con un plan corregido de un paso;
- la de conservación de criterios y periodos;
- las revisiones de SQL.

**Pruebas (`verificar_dependencias_plan.py`, 16):**
- **Conservación:** se conserva la dependencia SQL → RAG; si la corrección la pierde, se rechaza; si añade o redirige una dependencia, también.
- **Renombrado:** se acepta un renombrado completo y un intercambio de nombres que mantiene el paso destino; se rechaza un renombrado que apunta a otro paso.
- **Ambigüedad:** se rechazan los identificadores repetidos o vacíos en la corrección; en el plan original, bloquean sin llamada.
- **Referencias no acreditadas:** una referencia a un paso inexistente, una a uno posterior, o una mezcla con autodependencia, bloquean sin llamada.
- **Guarda documental:** sigue actuando sobre un plan corregido de un paso.
- **Conservación de la evidencia real:** de los más de 100 planes listos grabados en las tres ejecuciones, solo son corregibles las tres autodependencias registradas (P3b R3 de la batería; P6 R1 y R3 de la segunda revalidación).

**Regresión:** 1669 pruebas, 37 omitidas, 0 fallos.

**Mutantes de la guarda:**
- Primera tanda, sobre `90197e7`: 15 de 16 (`mutantes_dependencias_resultado.txt`). Sobrevivió «referencia inválida restante aceptada»: la revalidación del orquestador ya la rechazaba, pero ninguna prueba fijaba que la detecte la guarda propia. Se añadió la prueba.
- **Tanda final, sobre `8be70ef`: 16 de 16 detectados** (`mutantes_dependencias_resultado_final.txt`).

**Congelación vigente:** `bateria_revalidacion_3/congelado/indice.json` sobre `90197e7` (registrada en `be9a949`), con el backend en `referencia_r19`. Los commits posteriores solo añaden pruebas y registros, que no forman parte de lo congelado; la prueba de coherencia de la congelación sigue pasando (32/0).

**Impacto en llamadas (definitivo):** como máximo **una llamada más por petición**, y solo ante una autodependencia sin otros errores (`gpt-5.4-mini`, unos 0,0015–0,003 USD y 2–3 s). En la batería se esperan 2–4 llamadas (unos 0,01 USD y unos 10 s). La cota teórica sigue siendo ≤ 75 llamadas, ≤ 0,23 USD y ≤ 4 min.

## Límites

- **Sin validación real.** El revisor puede seguir equivocándose con el periodo aunque lo reciba acreditado, y entonces bloquea. Una corrección del plan puede seguir siendo inválida, y entonces se detiene.
- **La guarda de P8** convierte una sobrecorrección en una parada clara y anticipada; no la evita.
- **La asociación columna-cita del plan de salida no se verifica** (P7, arriba).

## Congelación y propuesta de revalidación

- **Tercera revalidación:** `bateria_revalidacion_3/`. La congelación vigente es la de `90197e7`, con el código en `referencia_r19`, que solo cambia `planner_service.py` respecto de r18. La congelación anterior, sobre `874d910` con r18, se conserva en `congelado_874d910/`. Mismos 17 casos, preguntas, referencias, criterios y 3 rondas.
- **Límites:** 5,50 USD, 75 peticiones y 600 intentos en total; 3,00 USD y 200 intentos por ronda.
- **Coste previsto:** unos 3,1–3,4 USD. La segunda revalidación costó 3,06 USD; se añaden las correcciones del plan (unos 0,01 USD) y los tokens del periodo acreditado en las revisiones del estado con periodo (insignificantes).
- **Requisitos:** saldo en OpenAI de al menos 6 USD, y empezar con más de 1 h 40 min hasta las 00:00 UTC, para que las tres rondas puedan arrancar con el margen de 60 minutos.
