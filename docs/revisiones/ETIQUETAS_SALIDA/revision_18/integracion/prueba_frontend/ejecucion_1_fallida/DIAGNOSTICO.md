# Prueba desde el frontend, ejecución 1: FALLIDA. Diagnóstico offline (sin llamadas)

**Ejecución:** 2026-11-05, trace `176fb1838898`, conversación `3a915e28-55f3-4d07-92e1-d373cc3e2e16`.
- Backend en el puerto 8001: código = `referencia_r4`, con los modelos de la validación.
- Se conserva como **fallida**. No se repitió nada y no se hicieron llamadas de pago.

## Evidencia conservada

| Fichero | Contenido |
|---|---|
| `servidor_8001_original_utf16.log` | El log tal como lo escribió `Tee-Object` (UTF-16, texto con mojibake cp850) |
| `servidor_8001_utf8.log` | El mismo log recodificado sin pérdida: 64/64 líneas UTF-8 leídas como cp850 y restauradas |
| `respuesta.json` | La respuesta HTTP que recibió el frontend |
| `turno_persistido.json` | La fila de `conversation_turns` (solo lectura): `analysis_state = {"execute_scope_ids": []}`, `context_reliable = false` |
| `reconstruir_offline.py`, `reconstruccion.json`, `entrada_interprete_1.json`, `correccion_recibida.txt` | Reconstrucción |

**Estado de la base tras la prueba:**
- `conversation_turns`: 385 (+1);
- `documentary_rules`: 4 filas sin cambios. La comprobación por regla no llegó a ejecutarse.

## Qué pasó

- El plan fue correcto: `step_1` `rag_search` y `step_2` `sql_query`, que depende de `step_1`.
- **Intento 1 del intérprete del estado (mini):**
  - `step_1` sobre `support.cases`: population, priority y sla_rule (`membership`);
  - **un segundo scope `step_2` sobre `support.agents`,** con la única clave `agent_name`, de `kind=output`;
  - `execute_scope_ids = ["step_1"]`;
  - su propio mensaje dice que es «una población de agentes asignados solo como etiqueta de salida».
- **Rechazo:** `merge_analysis_change` lo rechazó con «Se declaró una salida para una población que no se ejecuta».
- **Corrección (intento 2):** repitió la misma estructura y solo cambió las citas. Su mensaje: «Se corrige la
  extracción de citas…».
- **Resultado:** `step_2` quedó como `analysis_preparation_failed` y la síntesis publicó solo la documentación,
  con «Información pendiente». El recuento no se publicó.
- **Es un bloqueo conservador, no una respuesta errónea.**

## Reconstrucción offline con el flujo real

`reconstruir_offline.py`:
- toma el plan y las dos decisiones del log;
- los pasa por `OrchestratorService._prepare_sql_steps`, `AnalysisStateService.resolve` y
  `merge_analysis_change`, con el código actual, sin LLM ni red.

**Resultado:**
- **Exacta:** las 4 líneas de preparación coinciden con las del servidor; 2 llamadas al intérprete; el mismo fallo
  del paso y el mismo estado final.
- **El contrato «UN PASO SQL, UNA POBLACIÓN BASE» estaba en el prompt.** Dice expresamente que un atributo de otra
  entidad que solo se muestra o etiqueta es `kind=output` en su scope, sin crearle un scope propio. El intérprete
  lo incumplió en el intento 1.
- **`documentary_context`:** solo la dependencia pendiente `step_1`, sin evidencia recuperada. Era el mismo tipo de
  entrada que en V1 y V2.

## Por qué la regla de población única no cubrió esta variante

- **Condición del código:** `SINGLE_POPULATION_ERROR` solo se activa si
  `len(set(change.execute_scope_ids)) != 1`, es decir, solo cuenta los scopes **ejecutados**.
- **La variante original** (la primera V1 integrada) tenía dos scopes ejecutados, así que la regla la detectaba.
- **Esta variante** ejecuta uno solo (`["step_1"]`) y pone el atributo relacionado en un **segundo scope que no se
  ejecuta**. Para la regla es una población única: `regla_poblacion_unica_activada = false` en los dos intentos.
- **Qué la detecta:** solo `merge_analysis_change`, por otra vía (`request_output` de un scope no ejecutado). Su
  mensaje, sin embargo, no explica el defecto ni cómo corregirlo.
- **Pruebas:** `ReglasPoblacionUnicaPasoTests` cubre dos scopes ejecutados, la corrección válida, las poblaciones
  independientes, la pérdida de criterios y las aclaraciones. **No cubre este caso**: un scope no ejecutado que
  solo contiene `output`.

## Qué recibió exactamente la corrección (`correccion_recibida.txt`)

Mensajes: `system`, `user`, `user`, `assistant` (la decisión 1) y `user` (la corrección). La corrección:
1. «El backend rechazó el cambio:»;
2. **«Se declaró una salida para una población que no se ejecuta.»** Sin el scope (`step_2`), la entidad
   (`support.agents`), la clave (`agent_name`) ni la acción esperada;
3. **no incluye `SINGLE_POPULATION_ERROR`;**
4. el texto genérico de toda corrección:
   - la regla de citas, con la frase **«Corrige la extracción de la cita»**;
   - la instrucción de modo («Mantén mode=new»);
   - «Si el rechazo trata … de las columnas o la agrupación …, decláralos kind=output». El intérprete ya lo había
     hecho, pero en el scope equivocado.

**Conclusión:**
- la corrección recibió un diagnóstico **no accionable**, y lo único concreto que se le pidió fue corregir citas;
- respondió exactamente a eso;
- no se puede atribuir el fallo de la corrección a la capacidad del modelo, porque no recibió la información
  necesaria.

## Recomendación: corregir el diagnóstico existente, no evaluar todavía el modelo del intérprete

**Por qué no evaluar todavía el modelo:**
- **El fallo del intento 1 no es sistemático con este contrato:**
  - antes de esta prueba, 3 de 3 ejecuciones reales (V1 interrumpido, V1 y V2 de `v1v2_b`) devolvieron un único
    scope al primer intento, con el atributo del agente como `output` de `support.cases`;
  - esta es la primera excepción, en la misma configuración: el intérprete es `gpt-5.4-mini` en el arnés y en el
    servidor.
- **La corrección nunca recibió un diagnóstico accionable,** así que no hay evidencia sobre lo que el modelo haría
  con uno.
- **El modelo del intérprete no es configurable:** es el del planificador, fijo en el código. Evaluarlo exigiría un
  cambio de producción y varias ejecuciones de pago para tener una señal.

**Cambio propuesto** (pequeño y determinista; pendiente de tu autorización):
1. **Ampliar el diagnóstico existente.**
   - Cuándo: en `mode` distinto de `clarify`, un scope **no ejecutado** con cambios `kind=output`.
   - Qué: la única corrección recibe, junto al error actual, un diagnóstico tipado que nombra el `scope_id`, la
     entidad y las claves:
     - si solo muestran, agrupan o etiquetan los registros de la población ejecutada (`<scope ejecutado>`), van como
       `kind=output` en ese scope, con su cita literal, y el scope sobrante se elimina;
     - si se pide contarlas o listarlas por sí mismas, son una población independiente y van en otro paso.
   - Encaja en el mecanismo actual: es la misma ruta que combina el error de `merge` con `SINGLE_POPULATION_ERROR`.
2. **Nada más cambia:**
   - sin fusión automática: el backend no mueve claves;
   - la salida corregida pasa por las mismas validaciones (`merge`, revisión del estado y barrera del orquestador);
   - si se repite la estructura, el paso sigue fallando igual.
3. **Pruebas sin red:**
   - reproducción de esta ejecución con las dos decisiones registradas: la corrección debe nombrar `step_2`,
     `support.agents` y `agent_name`, y el paso sigue bloqueado;
   - una corrección válida (un scope y el agente como `output`) pasa por la revisión existente;
   - un scope no ejecutado sin `output` (permitido en otras situaciones) no cambia;
   - mutantes uno a uno;
   - la regresión completa.
4. **No se toca, de momento,** el texto genérico de la corrección («Corrige la extracción de la cita»):
   - afecta a todas las correcciones, así que cambiarlo tiene más alcance;
   - si tras el diagnóstico tipado la corrección sigue respondiendo a las citas, es la siguiente opción: hacer
     condicional ese párrafo.
5. **Evaluar el modelo del intérprete solo si** la corrección vuelve a fallar con el diagnóstico accionable. Hacerlo
   requeriría hacer configurable esa etapa, como ya se hizo con las demás.

## Validación siguiente (por la API HTTP real; no ejecutada, se presupuestará tras el parche)

- **La hará Claude contra `POST /api/query`** en el puerto 8001, sin prueba manual.
- **Servidor:** el mismo arranque comprobado (variables de modelo, `verificar_arranque.py`), lanzado por un lanzador
  que instala en el proceso del servidor una guarda **solo de registro y tope de gasto**, sin cambiar los parámetros
  de las peticiones, para que la configuración sea equivalente.
- **Turnos:** E6 en una conversación nueva; después el listado de Atlas y «¿Y cuántas son en total?» en otra.
- **Criterios:** los mismos de E6, C5a y C5b.
- **Presupuesto:** se presentará antes de ejecutar.
