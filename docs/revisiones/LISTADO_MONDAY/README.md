# Síntesis de un listado filtrado de Monday (D19)

Estado: corregido, probado localmente y validado en una ejecución real
(`ronda_real_2026-10-28/`): `success` sin correcciones de síntesis y con
fuentes iguales a la referencia del tablero.

## Defecto

En la ronda real de filtros (`FILTROS_MONDAY/ronda_real_2026-10-28/`, caso 3),
el filtro literal devolvió 3 tareas correctas, pero la síntesis se rechazó tras
su única corrección:

- **intento 1:**
  - `operation_unknown_evidence`: la operación citó `step_1`;
  - `reference_invalid`: un claim apuntaba a
    `step_1.result_summary.total_count`;
- **intento 2:** `claim_not_single_value` en tres claims.

## Reproducción local (antes de editar)

- `reproduccion_antes_15.txt`: primera versión de la suite contra el código
  previo: 4 fallos y 3 errores de 15.
- `reproduccion_antes.txt`: suite final (18 pruebas) contra los archivos de
  síntesis previos: 2 fallos y 5 errores.
  - Las 11 que pasan son las reproducciones (la validación ya rechazaba esas
    salidas) y las regresiones que no dependen del cambio.

## Diagnóstico

### Revisión estática del contrato

Se rehízo la evidencia del caso 3 con una lectura de solo lectura del tablero y
sin LLM.

- **El resumen de Monday no indicaba cómo citarse:**
  - era un bloque aparte con `step_id` y `result_summary`, pero sin
    `evidence_id`;
  - la única forma válida de respaldar su `total_count` era una indirección
    que el formato no mostraba: el `evidence_id` de una tarea con
    `field=result_summary.<campo>`.
  - En SQL el resumen va dentro de la propia evidencia, que sí tiene
    `evidence_id`.
- **Los campos públicos de las tareas no tienen valores afirmables:** nombre,
  estado y grupo no contienen cifras, fechas ni códigos; solo `url` e `id` los
  contienen.

### Repetición diagnóstica única del caso 3

- **Herramienta:** `diagnostico/diag_d19_case3.py`, en proceso, sin cambiar el
  código.
- **Por qué no bastaba el mecanismo existente:** `SYNTHESIS_DEBUG_DIR` se
  activó, pero solo registra cuando actúa el revisor de recuperación, es decir,
  con resultados no completos. Este resultado era completo.
- **Captura:** se hizo solo en ese proceso. Los cuerpos y los claims quedaron
  fuera del control de versiones, en el scratchpad de la sesión. Aquí solo se
  guarda `diagnostico/resumen_repeticion.json`: códigos, fuentes, campos, tipos
  detectados e identificadores, sin cuerpos ni citas.

Resultado: de nuevo `synthesis_validation_error` (200, 18,7 s).

- **Los dos intentos** listaron las tres tareas sin ninguna cifra. Además
  declararon un claim `question_parameter` cuyo texto era la etiqueta del
  filtro, que es una palabra y contiene cero valores.
- **Intento 1:** además, la operación citó `step_1` (`operation_unknown_evidence`
  y `uncovered_step`).
- **Intento 2:** la corrección arregló la operación, porque citó las tres
  evidencias, pero mantuvo el claim de la etiqueta. El mensaje
  ("text debe contener un único valor") no decía qué hacer con un texto sin
  valores.
- **Filtro:** devolvió los identificadores `13197483532`, `13197484812` y
  `13197485158`, idénticos a la lectura de referencia del tablero. La
  referencia usa el texto visible de la columna `Prioridad`, no índices ni
  `label_ids`: 3 de las 5 tareas del tablero.

### Causa

1. **`step_id` como evidencia:** el formato no distinguía el resumen de la
   consulta de las evidencias citables ni decía con qué `evidence_id` se cita
   ese resumen.
2. **Claims sin un único valor:** el contrato no definía "valor" como lo hace
   el backend. "Identificador" y "parámetro" admitían palabras (etiquetas,
   nombres), y la corrección no indicaba la acción.

En la ronda real, los tres claims del intento 2 no se registraron. Su patrón
(tres defectos y ningún valor sin declarar) es compatible con la misma causa,
pero solo la repetición la confirma.

## Corrección

La validación no se relaja: un `step_id` nunca es evidencia y cada claim
contiene exactamente un valor.

- **Evidencia pública** (`_build_evidence`): cada resumen sin `evidence_id`
  declara `evidencias_citables`, los `evidence_id` de su consulta. Con un
  resultado vacío es la evidencia vacía.
- **Prompt de síntesis:**
  - el bloque de resumen no es citable; en `operations` se citan sus
    `evidencias_citables`, y sus campos se citan con una de ellas y
    `field=result_summary.<campo>`;
  - "valor" se define igual que en el backend: una cifra, fecha, hora o
    código con dígitos. Nombres, estados, etiquetas y términos de la pregunta
    o del filtro no se declaran, tampoco como `question_parameter`. Si no hay
    valores, `value_claims=[]`.
- **Corrección:**
  - `step_evidence_ids`: el mapa de cada consulta a sus `evidence_id`;
  - `value_claim_granularity`: para cada claim que no tiene exactamente un
    valor, su posición, su texto y `values_found`, calculado con el mismo
    extractor que valida;
  - la instrucción dice que con `values_found=0` hay que retirar el claim y
    con más de uno separarlos;
  - el mensaje existente de `value_claim_issues` no cambia.
- **`ValueClaim.text`:** su descripción usa la misma definición de valor.
- No hay excepciones por proyecto, etiqueta ni pregunta. El código no contiene
  casos de negocio.

## Archivos

- `backend/app/services/synthesis_service.py`
- `backend/app/models/synthesis_models.py`
- `verificar_listado_monday.py`: nueva hoja de la cadena.

Diff aislado: `LISTADO_MONDAY.diff` (477 líneas).

## Pruebas (18, servicios simulados)

- **Reproducción (`ListingReproductionTests`):**
  - la secuencia del registro real;
  - la secuencia de la repetición diagnóstica, con sus códigos exactos;
  - `step_id` nunca se acepta;
  - los claims sin exactamente un valor siguen rechazándose.
- **Contrato (`ListingContractTests`):**
  - el resumen declara sus evidencias citables, también con un resultado
    vacío;
  - el resumen se cita a través de cualquier evidencia de su consulta;
  - la corrección incluye el mapa de consultas y la granularidad, y omite la
    granularidad si no hay defectos de ese tipo;
  - el prompt define los valores afirmables.
- **Integradas plan → filtro literal → `MondayService` real → síntesis →
  `/api/query` (`MondayListingApiTests`):**
  1. un filtro literal con varias coincidencias devuelve un listado válido; los
     identificadores de las fuentes son los de la lectura de referencia (texto
     visible) y ninguno pertenece a otra etiqueta;
  2. una referencia equivocada (`step_1`) se corrige con las evidencias
     reales;
  3. un listado con granularidad válida no necesita corrección, y el claim de
     la etiqueta diagnosticado se corrige retirándolo;
  - además, los nombres declarados como claims siguen fallando tras la única
    corrección.
- **Conservación (`BackedValuePreservationTests`):**
  - nombres, conteo, identificador y fecha respaldados se publican sin
    cambios;
  - un conteo respaldado con un campo no relacionado sigue rechazándose.
  - Este recorrido es de `SynthesisService` con `append_scope`, no de la API.
    La evidencia pública de Monday no expone fechas ni identificadores, así
    que esos valores proceden de un paso SQL.

**Resultados:**

- antes de la corrección: 7 de 18 fallan;
- después: 18 de 18 (`resultado_despues.txt`);
- regresión completa: 777 de 777, en la cadena y en todas las clases
  (`regresion.txt`).

## Límites

- **Depende del modelo:** el prompt y la corrección guían al modelo, pero no
  garantizan que lo cumpla. Si repite el defecto tras la única corrección, la
  respuesta sigue siendo `synthesis_validation_error`. No es salida parcial,
  porque ese defecto no es una afirmación de recuperación.
- **Evidencia pública de Monday sin fechas ni identificadores:** no expone
  vencimientos ni el id del elemento, así que un listado de Monday no puede
  citar esas fechas. No se amplió en esta etapa.
- **Un claim sin valores sigue siendo un defecto bloqueante,** aunque no
  afirme ninguna cifra. Se mantuvo para no relajar la validación.
- **Comprobación del filtro:** compara identificadores en las pruebas
  locales y en la repetición diagnóstica. La ronda real anterior solo comparó
  recuentos.
- **Validación real:** una sola ejecución; no demuestra que el modelo cumpla
  siempre el contrato.

## Comprobación real propuesta (pendiente de autorización)

Repetir una vez el caso 3 de la ronda de filtros en una conversación nueva:
"¿Qué tareas del proyecto Boreal tienen prioridad Alta?".

**Se espera:**

- `status=success`;
- tres fuentes de Monday cuyos `item_id` coincidan con la lectura de
  referencia del tablero;
- las tres tareas en la respuesta;
- ningún `[SYNTHESIS CORRECTION]`, o uno con `outcome=corrected`.

**Si falla**, se registra sin repetir.
