# Contrato y ciclo del intérprete: «un paso SQL, una población base» (sin llamadas)

Fecha: 2026-11-05. Aplicado en `prototype` (rama `integracion/revision-18`, sin commit) y reflejado en
`prototype_r18`. Diff: `CAMBIOS.diff`. Bases en `base/`: el código integrado, igual al manifiesto de integración.
Diagnóstico de partida: `../v1_diagnostico/DIAGNOSTICO.md`. **Sin G1-G5 ni fusiones automáticas.**

## Cambio (`analysis_state_service.py`)

**1. Contrato del intérprete** (`STATE_SYSTEM_PROMPT`).
- La frase «Separa dominios o entidades diferentes en scopes diferentes.» pasa a ser «… cuando sean poblaciones
  distintas; un atributo de otra entidad no es una población.».
- Se añade el bloque **«UN PASO SQL, UNA POBLACIÓN BASE»**:
  - cada invocación corresponde a un único paso SQL y `execute_scope_ids` contiene exactamente un scope;
  - los atributos de entidades relacionadas que solo se muestran, agrupan o etiquetan son `kind=output` de ese
    scope, con su cita literal;
  - las consultas independientes siguen separadas, porque el planificador las reparte en pasos;
  - no se fusionan poblaciones independientes ni se convierte en salida una población que se pide contar o listar
    por sí misma; si el paso exige varias, se devuelven y el paso se detiene.

  Es genérico: el ejemplo es «un nombre o una categoría de otra tabla», sin reglas de dominio.
- **El prompt del revisor no cambia.**

**2. Comprobación dentro del ciclo existente** (`AnalysisStateService.resolve`).
- Si un intento (`mode` distinto de `clarify`) no tiene exactamente un scope en `execute_scope_ids`, ese intento
  falla con `SINGLE_POPULATION_ERROR`. Si `merge_analysis_change` ya había detectado otro defecto (por ejemplo, el
  léxico), **los dos van en el mismo mensaje**, así que la **única corrección** los recibe juntos.
- La comprobación ocurre antes de la revisión, de modo que una propuesta con varios ámbitos no llega al revisor.
- **Sin cambios:**
  - el máximo de dos intentos;
  - las aclaraciones (`ScopeClarificationRequired` no se envuelve);
  - la barrera final del orquestador (`len(selected) != 1`);
  - la revisión del estado, que examina la respuesta corregida como hasta ahora.
- **Nada se fusiona ni se acepta por esta regla:** solo bloquea o pide corrección.

## Qué solicitudes cambian

| Solicitud | ¿Cambia? |
|---|---|
| **Intérprete del estado** (`AnalysisChange`), petición inicial | **Sí, en todos los pasos SQL:** el `system` crece 849 caracteres (20 638 → 21 487). Los mensajes de datos y de pregunta no cambian. Afecta a E3a, E3b, C1-C5b y V1 |
| Intérprete, petición de corrección | además del `system`, incluye `SINGLE_POPULATION_ERROR` **solo** cuando el intento tenía ≠ 1 scope. En las 23 respuestas grabadas de la revisión 18, solo V1 |
| Revisor del estado (`AnalysisStateReview`, `SameSelectionStateReview`) | no: el prompt es idéntico y los candidatos con varios ámbitos ya no le llegan |
| Planificador, revisión de alcance, generación, reparación y revisiones SQL, síntesis, extracción y comprobación documentales | no |

**Consecuencia:** las aprobaciones de E3a, E3b, E4 y C5a/C5b se hicieron con el contrato anterior del intérprete.
Por eso **ya no hay ningún caso aprobado con este código exacto**. El resto de sus peticiones no cambia. No se ha
repetido ninguno.

**Además, el backend integrado ya no coincide con `congelado_r3`.** `validar_integrado.py` se negará a ejecutarse
hasta fijar como referencia este nuevo código; requiere tu decisión.

## Pruebas (`verificar_reglas_automaticas.py`)

**`ReglasPoblacionUnicaPasoTests` (7)**, con los datos grabados de V1:

| Prueba | Resultado |
|---|---|
| V1 grabado | 1.ª petición = la grabada con solo el bloque nuevo; la corrección incluye el defecto léxico **y** el de la población; con la 2.ª respuesta grabada (dos ámbitos), **bloqueo** tras 2 intentos, sin llegar a la revisión |
| Corrección válida (un ámbito sobre `support.cases`, `agent_display` como salida) | pasa por la **revisión existente**; queda un único ámbito con `population`, `priority` y `sla_rule`, y la salida en `request_output` |
| Un ámbito desde el inicio | sin corrección ni mensaje nuevo; 2 llamadas |
| **Poblaciones independientes** en un paso (casos HIGH y agentes) | la corrección recibe la regla; si mantiene los dos ámbitos, bloqueo. Sin ningún ámbito, también se bloquea |
| **Pérdida de criterios** (la corrección de un ámbito retira `priority`) | la regla no aprueba nada: llega a la revisión existente, que ve exactamente la pérdida; con un rechazo, no queda corrección y se bloquea |
| Contrato | contiene las cinco frases de la regla y ya no la frase anterior |
| Aclaración y barrera | la aclaración no recibe la regla; la barrera del orquestador sigue en el código |

**Ajuste justificado:** `ReglasSeguimientoMismaSeleccionTests.test_recorded_failure_is_reproduced_without_typed_objection`
fijaba la petición del intérprete idéntica a la grabada. Ahora la compara con la grabada más solo el bloque nuevo
(`with_single_population_contract`); los demás mensajes siguen idénticos.

**Mutantes: 4/4 detectados por su prueba** (`mutantes_resultado.txt`):
- regla fuera del ciclo;
- el defecto de la población se pierde si hay otro error;
- el defecto se ignora si no hay otro;
- contrato sin la aclaración.

**Regresión:** 1277 pruebas, 1240 aprobadas, 37 archivadas, 0 fallidas, tanto en `prototype` como en
`prototype_r18`.

## Límites

- **Depende del modelo:** el intérprete debe seguir el contrato o la corrección. Si mantiene varios ámbitos, el
  paso se bloquea igual que antes (fallo controlado, sin cifras), pero ahora con una corrección que explica la
  regla.
- **La pérdida de criterios en la corrección** solo la detecta la revisión semántica existente (LLM). No hay G1-G5.
- **No validado con el modelo real.** V1/V2 y los casos aprobados no se han repetido.
