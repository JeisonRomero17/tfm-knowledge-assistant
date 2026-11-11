# Corrección de los fallos de la batería de mediciones

Fecha: 2026-11-11. Rama `correccion/bateria`, desde `f905ed1`. Sin llamadas de pago, sin fusión, sin etiqueta y sin push.

La batería ejecutada y sus resultados siguen intactos: `bateria_mediciones/`, congelada en `f10781d`, con resultados en `f905ed1`. No se modificó ningún fichero de esa carpeta.

## Causas, revisadas en conjunto

Los seis fallos comparten un patrón: **dos componentes del flujo tomaban decisiones incompatibles y ninguno podía resolver la pregunta válida**. Las guardas actuaron bien, porque no se publicó ningún dato erróneo, pero el flujo no tenía una salida coherente.

| Fallo | Causa en el código | Corrección |
|---|---|---|
| R1 P7 | El plan de salida acreditó `implicit_selection` con una cita literal y la generación añadió `ORDER BY invoice_id`. **El revisor no recibía esa decisión** y lo objetó como orden no pedido. La reparación quitó el orden y `assert_repair_preserves_output` la rechazó: contradicción entre la revisión y la conservación | El revisor recibe `accredited_ordering`, la misma decisión que conserva la guarda, con la regla de que un orden acreditado por citas literales no es `unrequested_order` ni `selection_order`. Si aun así lo objeta, la reparación recibe que debe conservarlo (`accredited_order_objected`). **La guarda no se relaja** |
| R1 y R3 P7, revisor | El esquema de la revisión no tenía sitio para las comprobaciones superadas: solo `issues` (defectos) y `errors` (texto libre que «debe ser []» pero bloquea siempre). El prompt pide revisar «conteo, listado, … identificadores», y el modelo anotó cada comprobación en `issues` («no falta ni sobra ningún campo», «No hay defecto por este motivo») y por coherencia puso `valid=false` | `aspect_checks` va **antes** de `issues`: una comprobación por aspecto con `status` (`satisfied`, `defect` o `not_applicable`). `errors` sale del esquema del modelo; solo lo rellena el backend. Coherencia tipada, sin leer el texto: un issue de un aspecto declarado sin defecto es una **revisión contradictoria** (bloquea como defecto de la revisión, no del SQL), y una comprobación `defect` sin su issue sigue bloqueando |
| R2 y R3 P7, `invoice_id` | El prompt del plan de salida dice «si no se especifican [campos], elige identificadores», y el modelo lo aplicó aunque la pregunta especifica número y estado | El prompt lo aclara. Hay dos reglas deterministas, solo para listados: (1) se retira el campo cuya cita es solo texto de selección si otro campo tiene texto propio, el mismo criterio que ya usaba `removable_output_columns`; (2) cada campo declara `request_kind` (`requested` o `default_identifier`) y, si hay algún campo pedido, se retiran los identificadores por defecto. Los campos `requested` nunca se retiran por (2), y los conteos y agrupaciones no se tocan. La generación no recibe `request_kind`, así que sus peticiones son idénticas a las grabadas |
| R3 P6 | El plan de salida tomó el filtro («¿Y de prioridad HIGH?») como campo, lo que forzó una «agrupación» y el SQL completo. El SQL generado era un conteo simple, así que `StructuredCountRequired` exigió `structured_query`, mientras que **el formato de la reparación en SQL completo prohíbe `structured_query`**: ninguna reparación podía pasar | El prompt separa filtros de campos. Cuando la agrupación fue el único motivo del SQL completo, la única reparación se ofrece en la vía estructurada y solo se acepta si se cumplen dos condiciones tipadas. Una: cada columna de agrupación queda fijada a un único valor (`eq`, o `in` con un valor) por un criterio de pertenencia del usuario (`degenerate_grouping`). Otra: la consulta conserva **todos** los criterios vigentes, con condiciones en cada uno que restringe (`structured_repair_keeps_criteria`). Una agrupación real o un filtro perdido se siguen rechazando |
| R3 P3b | El contexto del planificador incluye las ejecuciones del turno anterior con `step_id: "step_1"`, y el plan nuevo también se llama `step_1`. El modelo declaró `depends_on: ["step_1"]`, una dependencia de sí mismo | **Se mantiene el rechazo** (ver más abajo). Se corrige el contrato del planificador: `depends_on` solo nombra pasos anteriores del mismo plan (descripción del modelo y prompt), y el contexto que recibe el planificador nombra los pasos de turnos anteriores `previous_turn_step`, de modo que ya no comparten nombre con los del plan |
| R3 P8 | La corrección de D10 decía «elimina las keys cuyo único contenido sea ese periodo», y el modelo usó `action=remove` sobre `date_scope`, que nunca se guardó (análisis nuevo). La fusión rechaza un `remove` de una key ausente | El mensaje distingue las keys nuevas (omitirlas, sin `remove`) de las heredadas (`remove`), con una instrucción específica en lugar de «corrige la extracción de la cita». En la corrección única, un `remove` de una key **nueva que el propio rechazo señaló** es la omisión pedida; cualquier otro `remove` de una key ausente se sigue rechazando |

Ninguna corrección añade llamadas ni reintentos: todas actúan dentro de la corrección o la reparación únicas que ya existían.

## P7 de R2: ¿incumple `invoice_id` el contrato, o es demasiado estricto el evaluador?

**Incumple el contrato del producto; el criterio `sql_forma_exacta` se mantiene.** El contrato previo a la batería lo establece en tres sitios:

1. **Prompt del plan de salida** (anterior a r18): los identificadores se eligen solo cuando el listado **no** especifica campos. La pregunta pide «con su número y su estado».
2. **`removable_output_columns`** (contrato de la reparación): un campo cuya cita es solo texto de selección («facturas de Atlas») no es un campo pedido, y la reparación puede retirarlo.
3. **Revisión de la operación**: `output_fields` cubre «faltan **o sobran** campos». El revisor de R3 marcó `invoice_id` como sobrante.

P7 pasó en r13 con la proyección exacta (`invoice_number`, `status`), y ese criterio estaba fijado de antemano. La respuesta de R2 es correcta en contenido, pero el SQL proyecta un campo que no se pidió. No se cambia el evaluador.

**Caso de R2 (población citada con toda la pregunta):** ninguna regla sobre el texto puede separar «facturas de Atlas» de los campos pedidos sin reglas específicas de la pregunta. La primera regla no actúa, por diseño conservador. La segunda, `request_kind`, decide con la declaración del plan: si el plan marca `invoice_id` como `default_identifier`, se retira y se conservan número y estado. Si lo marca como `requested`, como hizo de hecho en R2, se conserva. Ese caso depende del modelo y del revisor.

## Revisión de la autodependencia (P3b): se mantiene el rechazo

Compartir el identificador `step_1` con un turno anterior no prueba qué quería el modelo. Una autodependencia puede querer decir «el turno anterior», pero también un paso del plan que el modelo olvidó, por ejemplo la recuperación documental. Si se borrara, el paso se ejecutaría sin una información que necesitaba. Como no se puede distinguir con seguridad, **se retiró la excepción**: `_normalize_plan_identity` vuelve a ser idéntico al de la base y R3 P3b sigue rechazándose.

La corrección queda en el contrato:
- Los pasos de turnos anteriores llegan al planificador como `previous_turn_step`, en las ejecuciones, en el foco reciente y en la aclaración pendiente.
- El prompt indica que, si un paso necesita información que ningún paso del plan obtiene, se añada ese paso.

Las pruebas acreditan lo siguiente:
- **El contexto del seguimiento no necesita `depends_on`.** Con las salidas reales de R2 P3b, el seguimiento que pasó sin dependencias, el paso preparado conserva el periodo heredado («esta semana») y añade la prioridad.
- **La ejecución anterior llega igual al planificador, salvo el nombre de la clave.** Se comprueba con su consulta y sus criterios.
- **Ningún contexto grabado de las tres rondas conserva un `step_id` de turnos previos.**
- **Una autodependencia sigue bloqueándose**, también en el orquestador con un `step_1` previo, igual que una dependencia ausente o fuera de orden. Una dependencia válida de un paso anterior del plan se conserva.

## Pruebas

| Comprobación | Resultado |
|---|---|
| `verificar_bateria_fallos.py` (nueva hoja de la cadena): los seis fallos reproducidos con las salidas reales grabadas, la causa demostrada en el código anterior y la corrección, con pruebas negativas de cada excepción | **50 pruebas, 0 fallos** |
| Conservación con **todas** las salidas reales de las tres rondas | Plan de salida: solo cambia R3 P7, de entre más de 30 planes. Agrupación degenerada: solo R3 P6. Planes rechazados: solo R3 P3b, de más de 50. Contextos del planificador: ninguno conserva `step_id` de turnos previos. Revisiones grabadas: sin comprobaciones, así que no hay contradicciones nuevas |
| Cadena encadenada y `run_all_verificar` | **1609 pruebas, 37 omitidas, 0 fallos** (antes 1559) |
| Mutantes, primera tanda (`mutantes_correccion.py`, sobre `f64f3a7`) | Una ejecución parcial, conservada en `mutantes_correccion_resultado.txt`: el sistema la detuvo por memoria tras 10 mutantes. La tanda **completa** se repitió de forma secuencial, comprobando antes de cada mutante que quedara al menos 1,2 GB libre (`mutantes_correccion_resultado_completo_f64f3a7.txt`): **29 de 30 detectados**. El mutante equivalente ya está corregido y se detecta. Sobrevive «la generación no marca la agrupación»: ninguna prueba ejecutaba `generate()`. Se añadieron dos que lo hacen con las salidas reales de P6 |
| Mutantes, segunda tanda (`mutantes_correccion_v2.py`, sobre `838c170`, el código revisado) | **37 de 37 detectados**, ninguno sobrevive (`mutantes_correccion_v2_resultado.txt`). Incluye el superviviente anterior y los de las excepciones revisadas |
| Arneses offline | Ejecutor de la revalidación 32/0 (reutiliza las 28 del de la batería); HTTP 23, E3b 9, medición 6, evaluadores 44 |

**Pruebas negativas de las excepciones nuevas:**
- **Vuelta a la vía estructurada:** se rechaza si se pierde el binding del periodo o queda sin condiciones, con una agrupación real (`in` con dos valores o sin el criterio), con un criterio documental o sin la población.
- **Omisión de una key nueva:** no cambia nada más de la corrección. No se aplica a keys guardadas, no señaladas o de otro ámbito, ni en el primer intento.
- **Retirada de campos:** los campos `requested` nunca se retiran; un listado solo con identificadores por defecto los conserva; los conteos y agrupaciones (E3b, E6, P5) no se tocan, aunque se declaren por defecto.

**Ajustes de pruebas existentes**, cada uno justificado por el cambio de contrato:
- `verificar_contradicciones_operacion.py` y `verificar_mapeo_salida.py` fijaban el texto del prompt sobre `errors`. Ahora comprueban que `errors` no está en el esquema del modelo y que `issues` solo recoge incumplimientos.
- `verificar_reglas_automaticas.py` exigía que la petición al plan de salida fuese idéntica a la grabada de E3b. Ahora es la grabada con **exactamente** el párrafo añadido y nada más.
- Tres pruebas de arnés fijaban `referencia_r15`. Ahora fijan `referencia_r16`, como en cada cambio de referencia anterior.

## Qué queda pendiente

- **Ninguna corrección está validada con el LLM real.** Las que actúan sobre lo que recibe el modelo (`aspect_checks`, `accredited_ordering`, los textos del plan de salida, el planificador y D10) solo reducen la probabilidad del fallo; las pruebas offline acreditan el contrato y el comportamiento determinista, no la respuesta del modelo.
- **R2 P7:** si la población se cita con la pregunta entera, la retirada de `invoice_id` depende de que el plan declare `request_kind` correctamente.
- **P3b:** sigue siendo un fallo cerrado si el modelo declara una autodependencia; la corrección reduce la probabilidad (contexto y contrato), no la elimina.
- **Una revisión contradictoria sigue bloqueando**, aunque ahora como «revisión no concluyente». Se eligió así para no aceptar defectos declarados.

## Congelación de la revalidación

`bateria_revalidacion/congelado/indice.json` sobre `8880be2`, con el backend igual a `referencia_r16` revisada. Referencias, plan y reglas son iguales a los de la batería ejecutada. La congelación anterior (`e4cb625`, con el backend sin revisar) se conserva en `congelado_e4cb625/`.

## Referencia de código

`integracion/referencia_r16/` (`indice.json` y `CAMBIOS.diff` frente a `9f92a69`): cambian 7 ficheros del backend; `orchestrator_service.py` vuelve a ser el de la base. `validacion_http/codigo.py` apunta a r16.
