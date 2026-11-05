# Prueba manual desde el frontend con referencia_r6 (ejecución 3): APROBADA

**Ejecución:** 2026-11-05, conversación `54b110e4-7dbb-4d18-8404-6be57a14716f`.
- **Servidor:** el del usuario en el puerto 8001, arrancado con `referencia_r6`.
- **Secuencia:** listado → aclaración → opción 2 → total 18.
- Sin cambios de código; el análisis fue solo de inspección y no hizo llamadas.

## Evidencia (sin sobrescribir las anteriores)

| Fichero | Contenido |
|---|---|
| `servidor_8001_original_utf16.log` | Copia del log que escribió `Tee-Object` en `../servidor_8001.log` (UTF-16, mojibake cp850), solo con esta ejecución: traces `ba314d18b18e`, `904a5ce3721d` y `eaca1502a798` |
| `servidor_8001_utf8.log` | El mismo log recodificado sin pérdida (165/165 líneas) |
| `respuesta_1_listado.json`, `respuesta_2_aclaracion.json`, `respuesta_3_opcion_2.json` | Las respuestas HTTP que pegó el usuario |
| `turnos_persistidos.json` | Los 3 turnos de la conversación (`conversation_turns` 395, 396 y 397), en lectura |

## Resultado

| # | Petición | Respuesta |
|---|---|---|
| 1 | «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.» | `success`: INV-1001, 1002, 1004 (PENDING), 1006 y 1007; SQL `… WHERE ("status" <> 'REJECTED') LIMIT 5` (28,6 s) |
| 2 | «¿Y cuántas son en total?» | `clarification_required`, aclaración `479294f4c7f342418f8946ee8f05e4e7`: «¿Quieres contar todas las facturas de Atlas o solo mantener el filtro de que no estén rechazadas?» (opciones 1 y 2) (5,8 s) |
| 3 | Opción 2: «Contar solo las facturas de Atlas que no estén rechazadas» | `success`: **18**; SQL `SELECT COUNT(*) … WHERE ("status" <> 'REJECTED')` (21,5 s) |

**Sobre el turno 2:**
- La revisión de ámbito clasificó la pregunta como `change_selection` (`implicit`) y pidió aclaración.
- En H3 (por HTTP) la misma pregunta se clasificó como `same_selection` y se respondió directamente.
- Es variación del modelo (mini) en la revisión de ámbito; la aclaración es una respuesta válida del flujo.

## La aclaración pendiente se consumió correctamente

**Qué envió el frontend:**
- Al pulsar una opción (`App.tsx`, `onChoose`), `queryAssistant` envía `question` = el rótulo de la opción,
  `clarification_id`, `clarification_option_id` y `conversation_id`.
- Con texto libre, `App.tsx` añade `clarification_id` mientras la aclaración está pendiente.
- El log del servidor no registra los identificadores; las dos vías convergen en el mismo resultado.

**Recorrido:**
1. **`api/query.py`** pasa `clarification_id` y `clarification_option_id` a `ask()`.
2. **`resolve_clarification_reply`:**
   - comprobó el identificador contra la aclaración pendiente del último turno (otro identificador habría devuelto
     HTTP 409; la respuesta fue 200);
   - asignó la opción 2 por su identificador o por la coincidencia exacta del rótulo;
   - registró `clarification_selection` y usó el rótulo como pregunta.
3. **Planificador:**
   - sin revisión de ámbito (`needs_scope_review` devuelve `False` con una aclaración pendiente; no hay
     `[SCOPE REVIEW]` en este turno);
   - formato `PendingClarificationPlan` con la «ELECCIÓN EXPLÍCITA VALIDADA»;
   - plan `ready` con `resolved_question` «Contar solo las facturas de Atlas que no estén rechazadas.»
     (razonamiento: «La aclaración fue resuelta explícitamente»);
   - sin `[PLANNER SQL FRAGMENT CORRECTION]`: el fragmento era válido.
4. **Orquestador:**
   - conservó `resolved_question` (sin aclaración pendiente la habría ignorado, y no aparece esa línea);
   - validó el fragmento con la pregunta original: `[CONTEXT] Fragmento SQL validado: step=step_1
     source=original_question`, que solo ocurre con una aclaración pendiente.
5. **Intérprete del estado:** `mode = follow_up`, `changes = []`, mismo `execute_scope_ids`; la revisión fue válida.
   Se conservó el filtro `status <> 'REJECTED'`.
6. **Persistencia:**
   - el turno 397 se guardó con `pending_clarification = null`;
   - como la aclaración pendiente solo existe en el último turno (`latest_pending` lee `turns[-1]`), quedó
     **consumida**;
   - el turno 396 conserva el registro de la aclaración `479294f4…`.

**Veredicto:** la opción 2 se procesó como **respuesta a la aclaración pendiente**, no como una consulta nueva; el
recuento (18) es el de la referencia.
