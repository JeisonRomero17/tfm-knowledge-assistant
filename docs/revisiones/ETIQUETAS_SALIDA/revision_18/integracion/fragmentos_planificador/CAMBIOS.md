# Fragmentos SQL del planificador: una corrección si faltan o no son literales (2026-11-05)

**Origen:** la prueba desde el frontend con `referencia_r5`, seguimiento «¿Y cuántas son en total?» (trace
`9ee3c1ceef5f`). El planificador devolvió el paso `sql_query` con `user_fragment = null` y la preparación SQL falló.
Diagnóstico en `../prueba_frontend/ejecucion_2/DIAGNOSTICO.md`.

**Código:** `planner_service.py` y `orchestrator_service.py`. Diff en `CAMBIOS.diff`, con las bases iguales a
`referencia_r5` por sha256. Nueva referencia: `../referencia_r6/indice.json` (huella `924d305c…`).

## Cambio

1. **`sql_fragment_defects(plan, question)`:**
   - recorre los pasos `sql_query` y marca `missing` (vacío) o `not_literal`;
   - reutiliza **la misma validación** de la preparación (`normalize_user_fragment`, política `USER_TEXT`).
2. **`correct_sql_fragments(...)`, una única corrección:**
   - **solo si hay defectos;** si no, no hay ninguna llamada;
   - envía al modelo del planificador `system`, `user`, el plan (`assistant`) y una instrucción (`developer`) que
     nombra cada paso defectuoso (`step_id`, herramienta, dominio y motivo). Exige el tramo continuo y literal de
     `current_question` con exclusivamente esa subconsulta; en un seguimiento que solo alude a la selección vigente,
     la pregunta actual tal cual. Prohíbe copiar `resolved_question`, `query` o el historial;
   - el formato de respuesta (`SQLFragmentCorrection`) **solo contiene fragmentos por `step_id`**: no se devuelve un
     plan nuevo;
   - **aplicación:** solo `user_fragment` de los pasos defectuosos, y solo si el fragmento propuesto supera la misma
     validación literal. Lo que viene para otros pasos se ignora. Por construcción, los pasos, herramientas, consultas,
     filtros, dependencias y el resto de campos no cambian;
   - **en cualquier otro caso no se aplica nada** (respuesta vacía, de otro tipo, en blanco o no literal) y el paso
     falla en la preparación como antes. No hay segunda corrección;
   - **el backend nunca asigna** la pregunta completa ni ningún otro texto por su cuenta;
   - **registro:** `[PLANNER SQL FRAGMENT CORRECTION]` con defectos, corregidos, rechazados e ignorados (solo
     `step_id` y motivos).
3. **Dónde se aplica:** en `plan_with_metadata`, tras la replanificación con metadata de Monday, solo con
   `status = ready` y `plan_format is QueryPlan` (sin aclaración pendiente).
   - Se decide con `plan_format` porque una solicitud nueva vacía `planner_context`, que pierde así
     `pending_clarification`, mientras el orquestador sigue viendo la aclaración.
   - **Lo detectó la prueba de aclaraciones:** la primera versión usaba `planner_context`.
4. **Orquestador:** el fallo de preparación distingue «El planificador no devolvió el fragmento literal de la
   solicitud SQL de este paso.» de «Falta un fragmento literal de la solicitud SQL.» (fragmento no literal).

## Lo que no cambia

- El esquema (`user_fragment: str | None`) y el prompt del planificador.
- La validación de `_prepare_sql_steps`, el tratamiento de aclaraciones (relleno con la pregunta resuelta en planes de
  un único paso SQL), `_normalize_plan_identity` y todas las validaciones posteriores.

## Pruebas

**`verificar_fragmentos_planificador.py`** (nueva hoja de la cadena), `FragmentosPlanificadorTests`, 10 pruebas:

| Prueba | Comprueba |
|---|---|
| Fallo grabado + corrección válida | 1 llamada `SQLFragmentCorrection`; la instrucción nombra `step_1`/`atlas`/«ausente»; solo cambia `user_fragment`; la preparación real llega al intérprete |
| Fallo grabado + paráfrasis (`resolved_question` o `query`) | rechazada (`not_literal`), plan intacto, sin 2.ª corrección; la preparación falla con el mensaje nuevo |
| Corrección vacía, `None`, en blanco o de otro tipo | no cambia nada |
| Planes válidos (H3 grabado, solo `rag_search`) | **0 llamadas** |
| `rag_search` + `sql_query` (depende de `step_1`) | solo se nombra el paso SQL; el documental conserva `null`; `depends_on` intacto; lo propuesto para `step_1` se ignora |
| Dos pasos SQL, uno válido y otro no literal | solo se nombra y corrige el defectuoso; el válido queda intacto |
| El backend nunca asigna la pregunta completa | sin respuesta, el paso queda sin fragmento |
| `plan_with_metadata` sin aclaración | `QueryPlan` y después `SQLFragmentCorrection`; con un plan válido, solo `QueryPlan` |
| `plan_with_metadata` con aclaración pendiente (y solicitud nueva) | sin corrección; rige la ruta de aclaración |
| Mensajes del orquestador | distinguen ausente de no literal |

**Resultados:**
- **Regresión completa:** **1296 pruebas, 1259 OK, 37 archivadas y 0 fallos**, las 1286 anteriores más 10.
  - **Sin ajustar fixtures:** una prueba existente con un paso SQL sin fragmento (`test_autonomous_request_…`)
    falló al principio porque su simulación devuelve un `QueryPlan` para cualquier llamada.
  - Se corrigió en el **código**: una respuesta de otro tipo no corrige nada. La prueba pasa sin cambios y registra
    la corrección rechazada.
- **Mutantes, uno a uno** (restaurado y comprobado con `cmp`), los 5 matados:

| Mutante | Resultado |
|---|---|
| M1, sin corrección | 12 fallos |
| M2, aplicar fragmentos no literales | 2 |
| M3, corregir también con aclaración pendiente | 1 |
| M4, el backend asigna la pregunta completa | 6 |
| M5, llamar sin defectos | 2 |

**Arneses:** `prueba_validacion_http_offline.py` 23/23. `codigo.py` y `verificar_arranque.py` exigen ahora
`referencia_r6`.
