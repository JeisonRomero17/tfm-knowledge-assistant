# E6, revisión 14 · ejecución real `d05d7ef08825`: fallida en la preparación del estado

**Registro de la ejecución:**

- trace `d05d7ef08825`; conversation_id `8d7c8b67-6e70-4d24-8784-06db9de3fd73`;
- fecha: 2026-10-30, en una conversación nueva desde el frontend.

**Resultado:** `status=success` con `partial_tool_failure`.

- El paso `step_2` (`sql_query`) terminó con `analysis_preparation_failed`:
  «No pude determinar con seguridad la población y los criterios de esta
  consulta».
- **No hubo generación ni ejecución SQL.**
- Esta ejecución **no valida ni refuta** las correcciones de la revisión 13
  (condiciones documentales, P4a, P5) ni las de `AUTORIZACION_TABLAS`.

**Sin cambios:** no hay cambios de producción, llamadas al LLM ni repetición
de la consulta.

## Reproducción local (`reproduccion_cita.py` → `reproduccion.json`)

**Cómo se reprodujo:** un intérprete simulado devuelve las dos decisiones
registradas, la original y su corrección, y se recorre
`AnalysisStateService.resolve` real.

**Resultado:** se reproduce exactamente:

- **2 llamadas** al intérprete, con el mismo error final;
- `normalize_evidence_quote` (política `USER_TEXT` de `literal_quote_service`)
  rechaza en ambos intentos **solo** la cita de `agent_assignment`
  (`kind=output`). Las de `population`, `priority` y `sla_rule` son literales.

| Intento | Cita de `agent_assignment` | Texto real de la pregunta | Por qué no es literal |
|---|---|---|---|
| Original | «por cada agente asignado**;** Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar»» | «…por cada agente asignado**?** Muestra el nombre del agente e incluye…» | Cambia `?` por `;`. `USER_TEXT` no admite cambios de puntuación |
| Corrección | «por cada agente asignado**;** incluye los casos sin agente como «Sin asignar»» | — | Une con `;` dos fragmentos **no contiguos**: omite «Muestra el nombre del agente e» |

**Citas continuas válidas** (las cuatro son literales):

- «por cada agente asignado? Muestra el nombre del agente e incluye los casos
  sin agente como «Sin asignar»» (el tramo continuo completo);
- «por cada agente asignado»;
- «Muestra el nombre del agente»;
- «incluye los casos sin agente como «Sin asignar»».

**Concatenaciones inválidas** (las cinco se rechazan): uniones con `;`, con
`.` en lugar de `?`, por yuxtaposición, y de dos partes no contiguas.

## Causa

1. **El contrato admite una sola cita continua por criterio,** pero la
   instrucción de salida del usuario abarca dos frases: el agrupamiento («por
   cada agente asignado») y la presentación («Muestra el nombre del agente e
   incluye… «Sin asignar»»). El modelo las unió con `;`, un separador propio,
   en lugar de citar el tramo continuo real o separarlas en dos criterios.
2. **El intento de corrección no recibe qué falló.** El mensaje de
   `normalize_evidence_quote`, que se reenvía tal cual, es genérico: «Un
   criterio no tiene una cita literal válida…».
   - No dice qué `key` falló ni qué cita se rechazó (`correction_message_names_the_key=false`,
     `…shows_the_rejected_quote=false`).
   - No dice que el defecto es la unión de fragmentos.
   - Tampoco dice que se puede separar la instrucción en varias keys.
   - Consecuencia: la corrección reescribió también citas válidas
     (`population` y `priority`) y repitió la concatenación.

## Cambio propuesto (no aplicado; sin llamadas ni reintentos nuevos)

**C1. Rechazo específico.**

- `normalize_evidence_quote(value, question, key=None, kind=None)`; el
  parámetro es opcional, así que los usos actuales en las pruebas no cambian.
- Al rechazar, indica la `key`, el `kind` y la cita rechazada exacta, y
  recuerda la regla: «evidence_quote es **un** fragmento continuo de la
  pregunta, sin unir partes con separadores ni cambiar la puntuación».
- `resolve` pasa la key y el kind. El intento de corrección, que es el mismo
  único intento de siempre, recibe ese mensaje y la indicación de conservar
  sin cambios las citas no rechazadas.
- La validación sigue igual de estricta: no se reconstruye, se acerca ni se
  acepta ninguna cita parcial.

**C2. Dos formas válidas de citar una instrucción en varias partes,** en la
pauta del intérprete y en el mensaje de corrección:

- **(a)** citar el **tramo continuo real** que contiene todas las partes, con
  su puntuación original;
- **(b)** declarar **una key por parte**, del mismo `kind`, cada una con su
  propia cita continua. Por ejemplo, una key de agrupamiento y otra de
  etiqueta.

**Por qué no hace falta cambiar el modelo de datos:**

- el contrato ya admite varias keys `kind=output`;
- `bind_analysis_criteria` exige que **cada** cita de salida sea literal en la
  consulta del paso;
- `request_output` las guarda por key.

**Lo que se descarta:**

- convertir `evidence_quote` en una lista de citas, que cambiaría el modelo
  persistido y todos sus consumidores;
- unir o acercar automáticamente las partes de una cita rechazada.

**Pruebas propuestas** (suite nueva, revisores simulados):

- **Reproducción:**
  - intento original y corrección registrados: siguen rechazados;
  - el mensaje nombra `agent_assignment` y la cita;
  - las citas no rechazadas no aparecen como defecto.
- **Correcciones válidas:**
  - con el tramo continuo completo, se acepta y llega a `request_output`;
  - con dos keys de salida separadas, cada una con su cita continua, se
    aceptan;
  - las dos citas son literales en `step.query`, y `bind_analysis_criteria`
    no las rechaza.
- **Concatenaciones y cambios de puntuación:** las cinco se rechazan, también
  con C1.
- **Número de llamadas:** un solo intento de corrección; con dos fallos
  seguidos, el error final se conserva y no hay una tercera llamada.
- **Regresión completa.**

**Lo que sigue dependiendo del modelo:** que la corrección use el tramo
continuo o separe las keys. C1 y C2 le dan la información para hacerlo, pero
no lo garantizan. Si vuelve a concatenar, el paso falla igual, porque no hay
más reintentos.
