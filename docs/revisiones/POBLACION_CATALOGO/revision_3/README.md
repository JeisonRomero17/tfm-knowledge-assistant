# D13, revisión 3: exclusión mezclada en population

D13 sigue **parcialmente corregido**. Esta revisión no modifica D20.

## Origen

Repetición de la pregunta 2 de la validación manual: "Muéstrame 5 facturas de
Atlas que no estén rechazadas, con su número y su estado." Terminó en
`sql_compilation_error` **antes de la síntesis**, así que **no valida ni
invalida D20**.

## Diagnóstico (recorrido del log)

1. **Estado.** El intérprete guardó la exclusión dentro de population:
   "Facturas electrónicas procesadas por Atlas que no estén rechazadas.", con
   cita "facturas de Atlas que no estén rechazadas". La revisión LLM la
   clasificó como `base_only` y el estado la aceptó, porque no había ninguna
   comprobación determinista de esa separación.
2. **Compilación.** El generador puso `status <> 'REJECTED'` dentro de
   population con `value_quote: ""`. La garantía de la revisión 2 la rechazó
   porque no citaba el texto del usuario, aunque la cita existía en la
   `evidence_quote`. El mensaje pedía "una key propia", algo que la
   reparación SQL no puede crear: las keys proceden del contrato del estado.
3. **Reparación.** Siguió el mensaje e inventó `user_filter_1`. La
   comprobación de conservación vio que population perdía su comparación y
   la rechazó, correctamente. El formato estructurado no restringía los
   nombres de las keys.

**Responsabilidad mal repartida:** la separación entre identificación y
restricción se exigía en la compilación, que no puede crear criterios. La
reparación recibía una instrucción imposible.

## Corrección

| Etapa | Cambio | Qué sigue igual |
|---|---|---|
| **Preparación del estado** (`merge_analysis_change`) | Una population de origen usuario, nueva o modificada, que contiene una exclusión o negación (no, sin, ni, nunca, excepto, salvo, excluy…, not, without, except) se rechaza y vuelve al intérprete con la corrección única existente: la exclusión va en una key propia con su cita literal, y population queda solo con la identificación. | La population heredada idéntica no se revalida. "distint…" no se incluye porque en una identificación puede significar "varios". |
| **Compilación** (`compile_structured_query`) | Los mensajes piden acciones posibles en la reparación: escribir en `value_quote` el fragmento literal de `evidence_quote`, usar `ne`/`not_in` en la misma key, o declarar `answerable=false`. Prohíben crear keys y retirar la condición. | La garantía de la revisión 2: condiciones de population respaldadas por el texto del usuario y ningún valor negado afirmado. |
| **Formato estructurado** (`initial_generation_format`) | En generación y reparación, la key de cada binding solo puede ser una del contrato vigente. | El compilador también rechaza keys desconocidas. |
| **Conservación** (`assert_repair_preserves_conditions`) | Sin cambios. | Una reparación que pierde filtros sigue rechazándose. |

Con esta corrección, el estado del log no llega a la compilación: la
preparación lo devuelve al intérprete, que debe separar la exclusión. Si el
intérprete insiste, el paso falla en la preparación, sin respuesta y sin
perder la exclusión.

## Pruebas (`verificar_exclusion_poblacion.py`, nueva hoja; 12 pruebas)

**Real:**

- `AnalysisStateService.resolve`;
- `merge_analysis_change`;
- la preparación del orquestador;
- `initial_generation_format`;
- `compile_structured_query`;
- `assert_repair_preserves_conditions`;
- `SQLService._execute_checked`.

**Simulado:**

- el intérprete, los revisores y el generador LLM;
- la revisión de operación;
- PostgreSQL.

**Grupos de pruebas:**

- **Estado registrado:**
  - la decisión del log se rechaza y la corrección produce
    `population` + `status_exclusion` (cita "que no estén rechazadas");
  - el mensaje de corrección nombra la exclusión;
  - el contrato del paso lleva las dos keys.
- **Insistencia:** si el intérprete repite la population mezclada, el paso
  falla en la preparación.
- **Herencia:** la population heredada idéntica no se revalida.
- **SQL del estado corregido:** `"status" <> 'REJECTED'` y `LIMIT 5`; la
  explicación lista la exclusión.
- **Compilación:**
  - el fallo del log ahora pide citar `value_quote` y prohíbe crear keys;
  - una reparación que cita el texto del usuario conserva la condición y
    supera la conservación.
- **Rechazos conservados:**
  - la reparación del log con `user_filter_1` (conservación y clave
    desconocida);
  - el formato no admite keys fuera del contrato;
  - la condición inventada desde la descripción del catálogo;
  - las reparaciones que pierden filtros;
  - un valor negado afirmado (el mensaje pide conservarlo en la misma key).

**Resultados:**

- antes: 5 fallos y 3 errores;
- después: 12 de 12;
- regresión acumulada: 900 de 900, en la cadena y en todas las clases.

**Ajuste de una prueba propia:** en `verificar_poblacion_catalogo.py`, "Casos
sin respuesta de Cobalto." sigue rechazándose, pero ahora por el motivo más
específico (exclusión, en la preparación del estado). La expresión regular
acepta también ese mensaje.

Diff: `REVISION_3.diff` (307 líneas, 5 archivos).

## Límites

- **Detección léxica:** una exclusión expresada sin esas palabras (por
  ejemplo, "facturas aceptadas" en el sentido de "no rechazadas") no se
  detecta.
- **Exclusión solo en la cita:** si population omite la exclusión y no se
  crea su key, la limitación de la revisión 2 sigue vigente (depende del
  LLM).
- **Mezclas históricas:** las populations ya guardadas con una exclusión se
  heredan sin revalidar mientras no cambien.
- **Cumplimiento:** que la corrección separe la exclusión depende del modelo;
  si no lo hace, el paso falla sin respuesta.
- **Sin validación real:** no se ha repetido la pregunta 2 tras esta
  revisión. D20 sigue sin validar en real.
