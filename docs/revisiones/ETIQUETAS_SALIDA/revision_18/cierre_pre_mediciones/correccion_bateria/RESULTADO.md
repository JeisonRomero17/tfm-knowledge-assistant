# Corrección de los fallos de la batería de mediciones

Fecha: 2026-11-11. Rama `correccion/bateria`, desde `f905ed1`. Sin llamadas de pago, sin fusión, sin etiqueta y sin push.

La batería ejecutada y sus resultados siguen intactos: `bateria_mediciones/`, congelada en `f10781d`, con resultados en `f905ed1`. No se modificó ningún fichero de esa carpeta.

## Causas, revisadas en conjunto

Los seis fallos comparten un patrón: **dos componentes del flujo tomaban decisiones incompatibles y ninguno podía resolver la pregunta válida**. Las guardas actuaron bien, porque no se publicó ningún dato erróneo, pero el flujo no tenía una salida coherente.

| Fallo | Causa en el código | Corrección |
|---|---|---|
| R1 P7 | El plan de salida acreditó `implicit_selection` con una cita literal y la generación añadió `ORDER BY invoice_id`. **El revisor no recibía esa decisión** y lo objetó como orden no pedido. La reparación quitó el orden y `assert_repair_preserves_output` la rechazó: contradicción entre la revisión y la conservación | El revisor recibe `accredited_ordering`, la misma decisión que conserva la guarda, con la regla de que un orden acreditado por citas literales no es `unrequested_order` ni `selection_order`. Si aun así lo objeta, la reparación recibe que debe conservarlo (`accredited_order_objected`). **La guarda no se relaja** |
| R1 y R3 P7, revisor | El esquema de la revisión no tenía sitio para las comprobaciones superadas: solo `issues` (defectos) y `errors` (texto libre que «debe ser []» pero bloquea siempre). El prompt pide revisar «conteo, listado, … identificadores», y el modelo anotó cada comprobación en `issues` («no falta ni sobra ningún campo», «No hay defecto por este motivo») y por coherencia puso `valid=false` | `aspect_checks` va **antes** de `issues`: una comprobación por aspecto con `status` (`satisfied`, `defect` o `not_applicable`). `errors` sale del esquema del modelo; solo lo rellena el backend. Coherencia tipada, sin leer el texto: un issue de un aspecto declarado sin defecto es una **revisión contradictoria** (bloquea como defecto de la revisión, no del SQL), y una comprobación `defect` sin su issue sigue bloqueando |
| R2 y R3 P7, `invoice_id` | El prompt del plan de salida dice «si no se especifican [campos], elige identificadores», y el modelo lo aplicó aunque la pregunta especifica número y estado | El prompt lo aclara y, de forma determinista, un listado retira el campo cuya cita es solo texto de selección cuando otro campo tiene texto propio. Es el mismo criterio que ya usaba `removable_output_columns` en la reparación |
| R3 P6 | El plan de salida tomó el filtro («¿Y de prioridad HIGH?») como campo, lo que forzó una «agrupación» y el SQL completo. El SQL generado era un conteo simple, así que `StructuredCountRequired` exigió `structured_query`, mientras que **el formato de la reparación en SQL completo prohíbe `structured_query`**: ninguna reparación podía pasar | El prompt separa filtros de campos. Cuando la agrupación fue el único motivo del SQL completo, la única reparación se ofrece en la vía estructurada y solo se acepta si cada columna de agrupación queda fijada a un único valor (`eq`, o `in` con un valor) por un criterio de pertenencia del usuario (`degenerate_grouping`, tipado). Una agrupación real sigue rechazándose |
| R3 P3b | El contexto del planificador incluye las ejecuciones del turno anterior con `step_id: "step_1"`, y el plan nuevo también se llama `step_1`. El modelo declaró `depends_on: ["step_1"]`, una dependencia de sí mismo | `depends_on` solo nombra pasos anteriores del mismo plan (descripción del modelo y prompt). `_normalize_plan_identity` retira **solo** una autodependencia cuyo identificador nombra un paso de un turno anterior; cualquier otra dependencia ausente, circular o fuera de orden se sigue rechazando |
| R3 P8 | La corrección de D10 decía «elimina las keys cuyo único contenido sea ese periodo», y el modelo usó `action=remove` sobre `date_scope`, que nunca se guardó (análisis nuevo). La fusión rechaza un `remove` de una key ausente | El mensaje distingue las keys nuevas (omitirlas, sin `remove`) de las heredadas (`remove`), con una instrucción específica en lugar de «corrige la extracción de la cita». En la corrección única, un `remove` de una key **nueva que el propio rechazo señaló** es la omisión pedida; cualquier otro `remove` de una key ausente se sigue rechazando |

Ninguna corrección añade llamadas ni reintentos: todas actúan dentro de la corrección o la reparación únicas que ya existían.

## P7 de R2: ¿incumple `invoice_id` el contrato, o es demasiado estricto el evaluador?

**Incumple el contrato del producto; el criterio `sql_forma_exacta` se mantiene.** El contrato previo a la batería lo establece en tres sitios:

1. **Prompt del plan de salida** (anterior a r18): los identificadores se eligen solo cuando el listado **no** especifica campos. La pregunta pide «con su número y su estado».
2. **`removable_output_columns`** (contrato de la reparación): un campo cuya cita es solo texto de selección («facturas de Atlas») no es un campo pedido, y la reparación puede retirarlo.
3. **Revisión de la operación**: `output_fields` cubre «faltan **o sobran** campos». El revisor de R3 marcó `invoice_id` como sobrante.

P7 pasó en r13 con la proyección exacta (`invoice_number`, `status`), y ese criterio estaba fijado de antemano. La respuesta de R2 es correcta en contenido, pero el SQL proyecta un campo que no se pidió. No se cambia el evaluador.

**Límite de la corrección:** en R2, la cita de la población era la pregunta entera, así que ningún campo tiene «texto propio» acreditable y la regla determinista no actúa, por diseño conservador. Ahí dependen del prompt y del revisor. En R3, la regla sí retira `invoice_id`.

## Pruebas

| Comprobación | Resultado |
|---|---|
| `verificar_bateria_fallos.py` (nueva hoja de la cadena): los seis fallos reproducidos con las salidas reales grabadas, la causa demostrada en el código anterior y la corrección | **37 pruebas, 0 fallos** |
| Conservación con **todas** las salidas reales de las tres rondas | Plan de salida: solo cambia R3 P7, de entre más de 30 planes. Agrupación degenerada: solo R3 P6. Normalización del plan: solo R3 P3b. Revisiones grabadas: sin comprobaciones, así que no hay contradicciones nuevas |
| Cadena encadenada y `run_all_verificar` | **1594 pruebas, 37 omitidas, 0 fallos** (antes 1559) |
| Mutantes de las correcciones (`mutantes_correccion.py`, sobre una copia exportada de HEAD) | **Parcial: 10 de 31 evaluados.** El sistema detuvo la tanda por falta de memoria, sin que fuera un fallo del script. 9 detectados y 1 superviviente, «sin pasos previos», que era un **mutante equivalente** mal escrito (`sorted(set()) or …` no cambia nada); ya está corregido a `[] and …` y queda por repasar. Faltan los 21 restantes (P6, P7 y revisor) |
| Arneses offline | Ejecutor de la revalidación 32/0 (reutiliza las 28 del de la batería); HTTP 23, E3b 9, medición 6 |

**Ajustes de pruebas existentes**, cada uno justificado por el cambio de contrato:
- `verificar_contradicciones_operacion.py` y `verificar_mapeo_salida.py` fijaban el texto del prompt sobre `errors`. Ahora comprueban que `errors` no está en el esquema del modelo y que `issues` solo recoge incumplimientos.
- `verificar_reglas_automaticas.py` exigía que la petición al plan de salida fuese idéntica a la grabada de E3b. Ahora es la grabada con **exactamente** el párrafo añadido y nada más.
- Tres pruebas de arnés fijaban `referencia_r15`. Ahora fijan `referencia_r16`, como en cada cambio de referencia anterior.

## Qué queda pendiente

- **Ninguna corrección está validada con el LLM real.** Las que actúan sobre lo que recibe el modelo (`aspect_checks`, `accredited_ordering`, los textos del plan de salida, el planificador y D10) solo reducen la probabilidad del fallo; las pruebas offline acreditan el contrato y el comportamiento determinista, no la respuesta del modelo.
- **R2 P7:** si la población se cita con la pregunta entera, la retirada de `invoice_id` depende del modelo.
- **Una revisión contradictoria sigue bloqueando**, aunque ahora como «revisión no concluyente». Se eligió así para no aceptar defectos declarados.

## Referencia de código

`integracion/referencia_r16/` (`indice.json` y `CAMBIOS.diff` frente a `9f92a69`): cambian 8 ficheros del backend. `validacion_http/codigo.py` apunta a r16.
