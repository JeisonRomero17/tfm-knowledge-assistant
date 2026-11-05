# D20: palabras declaradas en value_claims

Estado a 2026-10-29: **corregido; probado localmente; validado en una ejecución
real** (`../../POBLACION_CATALOGO/validacion_manual/secuencia_2026-10-29.log`):
`success` sin corrección. Sin corrección no se escribió el diagnóstico, así que
no se observó si la regla de palabras actuó.

## 1. Ejecución diagnóstica real (observación)

- **Ejecutada por el usuario**, una vez, en una instancia en el puerto 8001
  con `SYNTHESIS_CLAIMS_DEBUG_DIR` (fuera del repositorio; no se tocaron el
  puerto 8000 ni `.env`).
- **Pregunta:** "Muéstrame 5 facturas de Atlas que no estén rechazadas, con
  su número y su estado."
- **Conversación:** `66eac394-e310-431f-a149-30ad7a61908c`.
- **Respuesta:** `failed`, `synthesis_validation_error`.
- **Log de la instancia:** no se entregó. La evidencia es la respuesta JSON y
  el registro `synthesis_claims_debug.jsonl` (2 líneas, `run` común).
- **Codificación:** el registro conserva el texto en UTF-8 (`á`, `—`). El
  `"MuÃ©strame"` de la respuesta mostrada es la decodificación de
  PowerShell 5.1, no un defecto del backend.

Los identificadores reales se sustituyen por `ID_1` … `ID_5`.
La evidencia SQL citada es `step_1_sql`.

### Intento 1 (`outcome=retry`)

Cuerpo: `Estas son 5 facturas de Atlas que no están rechazadas:` y cinco
líneas `- ID_n — <estado>` (estados: PROCESSED ×4, PENDING ×1).

| Valores extraídos (`answer_values`) | Declaración | ¿Respaldada? |
|---|---|---|
| `5` (number) | `value_claims[0]`: `5`, `evidence_value`, `result_summary.total_count` | Sí |
| `ID_1`…`ID_5` (identifier) | `value_claims[1,3,5,7,9]`: cada `ID_n`, `invoice_number`, fila 0…4 | Sí |
| — | `value_claims[2,4,6,8,10]`: `PROCESSED`/`PENDING`, `evidence_value`, campo `status`, fila 0…4 | El texto es **igual** al campo citado |

- **Valores que el validador extrae** de los claims rechazados:
  `values_found: []`. **Ninguno**; no son claims con varios valores.
- **Defectos:** solo `claim_not_single_value` en `value_claims[2,4,6,8,10]`.
  No falta ninguna declaración y ningún valor contradice la evidencia.

### Instrucción que recibió la corrección

- **`value_claim_issues`:** `PENDING: text debe contener un único valor` y
  `PROCESSED: text debe contener un único valor`.
- **`value_claim_granularity`:** los cinco claims con `values_found: 0`.
- **Texto fijo:** "values_found=0 indica que ese text no es un valor:
  retíralo de value_claims … no declares nada más (nombres, estados y
  etiquetas no son valores)".
- **`answer_values`:** las 6 entradas del intento 1.

### Intento 2 (`outcome=rejected`)

- **Cuerpo:** las cinco líneas, **sin** la frase del "5".
- **Declaraciones:** los cinco identificadores (respaldados) y de nuevo los
  cinco estados con su campo exacto.
- **Defectos:** `claim_not_single_value` en `value_claims[1,3,5,7,9]`, con
  `values_found: []`.

## 2. Causa confirmada (de esta ejecución)

**El rechazo se debió exclusivamente a que se declararon estados**, palabras
sin ningún valor reconocido, aunque coincidían exactamente con el campo
citado. Todos los valores del cuerpo estaban declarados y respaldados en los
dos intentos.

### Inconsistencia demostrada

- **Contrato:** `evidence_value` se describía como "valor de un campo de una
  evidencia citada", y un estado lo es. El mismo modelo decía que los estados
  "no son valores".
- **Instrucciones de la corrección:** se contradecían. El mensaje pedía que
  el text "debe contener un único valor", y la granularidad, retirarlo.
- **Validación:** rechazaba una respuesta sin ningún valor sin respaldo, por
  un defecto que no afecta a ningún valor.

### Frente a las hipótesis anteriores

- Las hipótesis A y B de `../diagnostico_declaraciones/` se referían a la
  ejecución **anterior** (intento 2 con `answer_values[0]:number` sin
  declarar). **Ninguna** describe esta: aquí el "5" se declaró y respaldó en
  el intento 1, y el intento 2 lo retiró del cuerpo.
- La causa de aquella ejecución **sigue sin observarse**.
- La firma registrada de la primera ejecución
  (`claim_not_single_value` en `value_claims[1,3,5,7,9]`) coincide con la
  forma observada ahora (pares identificador/estado). Es compatible, pero no
  queda confirmada.

## 3. Reproducción local

`reproduccion.py`: misma estructura con identificadores sintéticos y la
validación real.

- **Antes** (`reproduccion_antes.txt`): mismas firmas que en real en los dos
  intentos, la misma corrección y `SynthesisEvidenceError`.
- **Después** (`reproduccion_despues.txt`): sin defectos; aceptada en el
  primer intento, sin corrección y con `evidence_sufficient=true`.

## 4. Corrección

### Validación (`_claim_issues`, `_non_value_claim_supported`)

Una declaración sin valores reconocidos:

- **nunca** respalda un valor de `answer`, porque no entra en `declared`;
- **se admite** solo como `evidence_value` cuya referencia es válida y está
  citada y cuyo campo contiene **exactamente** ese texto:
  - una celda SQL o un campo de Monday igual, sin cambios de mayúsculas;
  - en un fragmento documental, literal (política `DOCUMENT`);
- **se rechaza** en cualquier otro caso, con `claim_not_single_value` y el
  mensaje "no es un valor ni coincide exactamente con el campo citado;
  retíralo de value_claims". Eso incluye: otro texto, otra fila u otro campo,
  traducción, evidencia inexistente o no citada, sin referencia,
  `question_parameter`, `derivation`, texto vacío o `result_summary`.

Los claims con varios valores conservan su mensaje ("text debe contener un
único valor").

### Corrección

`value_claim_granularity` solo enumera las declaraciones **rechazadas**. Una
palabra admitida ya no recibe la orden de retirarse.

### Contrato y prompt

- `ValueClaim.text` y `source` (`synthesis_models.py`) dicen lo mismo que la
  validación. `evidence_value` ya no se define como "valor de un campo".
- `SYNTHESIS_SYSTEM_PROMPT`, apartado 5, mantiene que las palabras no se
  declaran y añade la consecuencia exacta si se declaran.

### Lo que no cambia

- Rechazo de valores inventados, sin declarar, agrupados o con otra
  procedencia.
- Una corrección como máximo, y ninguna salida alternativa.
- Ninguna excepción por pregunta, proyecto ni prefijo.

## 5. Pruebas

Nueva hoja de la cadena: `verificar_declaraciones_palabras.py`, con 11 pruebas
y 11 subcasos de rechazo.

- **Estructura observada:** sin defectos; aceptada sin corrección.
- **Rechazos:** palabras sin respaldo exacto (11 formas); evidencia no
  citada; las palabras no cubren valores; identificador inventado; agrupados;
  una palabra sin respaldo sigue fallando tras la única corrección.
- **Fragmento documental:** palabra literal frente a no literal o con otras
  mayúsculas.
- **Corrección y contrato:** la granularidad solo enumera rechazos; el
  contrato y el prompt enuncian la regla.

### Ajustes justificados de pruebas anteriores (6 pruebas, 2 archivos)

Todas declaraban una palabra igual a su campo y esperaban un rechazo. El
impacto antes de ajustarlas está en `impacto_antes_de_ajustar.txt`.

| Prueba | Ajuste | Por qué |
|---|---|---|
| `verificar_identificadores_sintesis` · `test_declarations_reproduce_the_logged_signature` | `logged_second` ya solo da `value_undeclared answer_values[0]:number` | Los estados exactos dejan de ser defecto; el número sin declarar sigue rechazado. La firma antigua se documenta en un comentario. |
| `verificar_identificadores_sintesis` · `test_grouped_and_word_claims` | El estado rechazado no coincide con su fila; se añade que el exacto se admite | Conserva el rechazo de una palabra sin respaldo. |
| `verificar_listado_monday` · `names_as_claims` (2 pruebas) | Nombres como `question_parameter` | Los textos reales de D19 no se registraron. Se usa la forma que se sigue rechazando y que la repetición diagnóstica de D19 sí observó. |
| `verificar_listado_monday` · `test_claims_without_exactly_one_value_are_still_rejected` y `test_claim_granularity_issue_reports_how_many_values_were_found` | El nombre cita otro elemento (`step_1_monday_2`) | Conserva el rechazo de un nombre que no coincide con su campo. |

La validación real de D19 (`success` sin correcciones, sin claims de
palabras) y el rechazo de la etiqueta como `question_parameter` no cambian.

### Resultados (`regresion.txt`)

**923 de 923**, en la cadena y en todas las clases, con servicios simulados.

Diff aislado: `DECLARACIONES_PALABRAS.diff` (5 archivos).

## Límites

- **Sin validación real:** hace falta repetir la pregunta 2 una vez.
- **Primera ejecución sin explicar:** la causa del intento 2 de la ejecución
  anterior (número sin declarar) no se ha observado. Si se repite, la
  respuesta sigue fallando, correctamente, por `value_undeclared`.
- **Las palabras siguen sin comprobarse en el cuerpo:** una palabra de
  `answer` sin declarar no se valida, igual que antes. Declararla con su
  campo exacto no acredita que la frase la atribuya a la entidad correcta.
- **Diagnóstico temporal:** `SYNTHESIS_CLAIMS_DEBUG_DIR` sigue en el código y
  está desactivado por defecto. Hay que decidir si se retira tras la
  validación real.
- **Datos reales:** el archivo `synthesis_claims_debug.jsonl` con
  identificadores reales queda fuera del repositorio
  (`C:\Users\User\AppData\Local\Temp\tfm_d20_20261029_092316\`). Puede
  borrarse.
