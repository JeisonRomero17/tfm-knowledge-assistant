# E6, revisión 8: evidencia SQL anclada en código ejecutable

Estado a 2026-10-29: **implementado; probado localmente**.

- E6 **no** está validado en real.
- No se ha repetido la consulta.
- No hubo llamadas de pago ni cambios en `.env` ni en la base activa.

## 1. Pérdida de protección de la revisión 7 (confirmada)

**Antes de la revisión 7**, el revisor afirmaba un texto SQL, por ejemplo
`WHERE c.priority = 1`. El backend comprobaba que existía **como código**:
literales y comentarios eran lexemas opacos, así que una afirmación que solo
aparecía dentro de `'…'` o de un comentario se rechazaba.

**Con la revisión 7** (solo líneas), el revisor ya no afirmaba qué parte de la
línea era su evidencia. Con la línea `ORDER BY 1; SELECT 'WHERE c.priority = 1';`
el backend aceptaba la referencia y devolvía la línea entera. Reproducción con
el validador de la revisión 7 reconstruido: `reproduccion.txt`.

**Conclusión:** las referencias solo por línea no permiten distinguir el
código del contenido de un literal dentro de la misma línea.

## 2. Ajuste mínimo de representación

`SQLLineRef` añade un campo obligatorio:

- `code`: la expresión ejecutable exacta, dentro de las líneas citadas, en la
  que se apoya la evidencia.

`resolve_sql_refs` comprueba, en este orden:

1. **Candidato y rango.** `candidate_id` del candidato exacto, y rango de
   líneas válido y no invertido, como en la revisión 7. Las referencias
   obsoletas tras una reparación se rechazan.
2. **Lexemas del candidato completo.** Se usan los lexemas de **todo** el
   candidato (`_sql_evidence_token_spans`, con posiciones). Un comentario o
   un literal de varias líneas sigue siendo opaco aunque se cite una sola de
   sus líneas.
3. **Líneas con código.** Las líneas citadas deben contener algún lexema que
   no sea comentario ni literal de texto (`sin código SQL`).
4. **Expresión con código.** `code` debe contener algún lexema ejecutable: un
   literal solo no basta (`no contiene código ejecutable`).
5. **Expresión presente como código.** `code` debe coincidir, lexema a lexema
   y sin depender de los espacios, con lexemas completos del candidato dentro
   de esas líneas (`no aparece como código`).

El fragmento que usan las comprobaciones posteriores es el **tramo exacto** que
ocupa `code` en el candidato. Antes de la revisión 7 era la cita del revisor;
en la revisión 7, las líneas enteras.

**Los literales no se rechazan por estar en la línea:** `c.priority = 'HIGH'`
o `c.title <> 'c.status = ''OPEN'''` son evidencia válida. Lo que se rechaza
es presentar como código el contenido de un literal o de un comentario.

**Instrucciones sustituidas, no añadidas:**

- en `CRITERION_REVIEW_PROMPT`, `OPERATION_REVIEW_PROMPT` y el mensaje
  `developer`, "No copies texto del SQL" pasa a pedir `code` (la expresión
  ejecutable exacta de esas líneas), y se indica que un literal o un
  comentario no es código;
- la descripción del campo en el esquema dice lo mismo.

**Presupuesto:** no hay llamadas, reintentos ni reparaciones nuevos.

## 3. `soporte_citas_sql.py` (apoyo de pruebas)

**Defectos de la revisión 7:**

- elegía el tramo cotejando el fragmento con el texto **parcial** de las
  líneas. Una línea dentro de un comentario o literal de varias líneas podía
  parecer código;
- convertía una cita ausente en una referencia a **otro candidato**. El
  rechazo se producía por un motivo distinto, sin ejercitar la comprobación
  de código.

**Corrección:**

- la referencia siempre es del candidato recibido y `code` es la cita;
- el tramo es el menor que la **función de producción** acepta;
- si no hay ninguno, se cita donde aparece el texto (o todo el candidato) y
  el backend la rechaza por su motivo real;
- una prueba lo audita: nunca convierte una cita inválida en una referencia
  válida.

## 4. Comparación con el estado anterior

| Estado | Cómo se comprobó | Resultado |
|---|---|---|
| Anterior a la revisión 7 (reconstruido) | Copia temporal con backend, scripts, suites y `frontend/src/App.tsx` | **956 de 956** (`../revision_7/reconstruccion_anterior.txt`) |
| Revisión 7 (reconstruido) | Misma copia | **967 de 967** |
| Revisión 8 | Repositorio | **977 de 977**, en la cadena y en todas las clases (`regresion.txt`) |

**Corrección del informe de la revisión 7.** Allí la copia no incluía el
frontend y el resultado fue **955 de 956**, con un error en
`test_frontend_does_not_present_it_as_complete`. Lo describí como si la
comparación estuviera completa y no lo estaba. Repetida con el archivo del
frontend, da 956 de 956.

### Auditoría de rechazos esperados

Comparación de las 14 suites modificadas en la revisión 7 con su estado
anterior:

- **Mismo número de aserciones de rechazo** en todas.
- **Ninguna prueba retirada.**
- **`verificar_evidencia_criterios_sql`:** recupera sus nombres originales. La
  revisión 7 había eliminado el caso del literal de
  `test_code_inside_comment_or_string_is_not_criterion_evidence`; ahora se
  restaura y se rechaza, junto con los dos casos de comentario.
- **`verificar_cobertura_formulas` y `test_all_fragments_are_checked`:**
  vuelven a usar las citas originales (`'SQL inventado'` y
  `'FROM invented.table'`), ligadas al candidato real. Se rechazan por no
  existir como código, no por pertenecer a otro candidato.
- **`verificar_evidencia_revisor_sla` (la suite de la revisión 6):**
  - tres pruebas cambiaron de nombre y conservan su rechazo;
  - `test_non_literal_citation_on_an_admitted_sql_is_still_rejected` se
    restaura como recorrido completo;
  - `test_invented_citation_is_rejected` cambia el **motivo** esperado (no el
    rechazo): ahora es "no aparece como código".

## 5. Pruebas nuevas (`verificar_evidencia_revisor_sla.py`, `LiteralAndCommentEvidenceTests`)

- **El contraejemplo anterior** (`SELECT 'WHERE c.priority = 1'`) se rechaza.
- **Una condición legítima con literal** (`c.priority = 'HIGH'`) se acepta, y
  el fragmento es exactamente esa expresión.
- **Misma línea:**
  - `c.priority = 'HIGH'` y `c.title <> 'c.status = ''OPEN'''` se aceptan;
  - `c.status = 'OPEN'` (contenido del literal) se rechaza;
  - un literal solo se rechaza por no contener código.
- **Comentarios:** en la misma línea, en un bloque de varias líneas (citando
  la línea interior o el bloque) y dentro de un literal de varias líneas;
  todos rechazados.
- **Ubicación:** una expresión fuera de las líneas citadas se rechaza.
- **Referencias obsoletas:** con `code` válido, se siguen rechazando.
- **Cita registrada sin paréntesis:** se rechaza, a nivel unitario y en
  recorrido completo.
- **Auditoría del helper:** no convierte citas inválidas en válidas.
- **Recorrido completo:** un comentario presentado como código hace fallar la
  revisión con `Evidencia del revisor`.

## 6. Garantía preservada

Toda evidencia SQL que acredita un revisor es una secuencia exacta de lexemas
ejecutables del **candidato exacto** revisado, dentro de las líneas que cita.
Lo que solo existe dentro de un literal o de un comentario no cuenta como
código, aunque comparta línea con código.

Es la garantía de antes de la revisión 7, más la vinculación al candidato y
a su ubicación, que permite rechazar referencias de otro candidato u
obsoletas. Una referencia válida sigue sin demostrar respaldo semántico.

## 7. Diferencias pendientes antes de otra ejecución real

1. **Vuelve a haber copia de texto.** `code` es texto copiado. La revisión 7
   eliminaba la copia, pero perdía la protección. Ahora la protección
   depende de que el revisor copie bien una expresión corta de las líneas
   numeradas.
   - **La cita registrada se seguiría rechazando:** `END > INTERVAL '8 hours'`,
     sin el `)`, no se acepta (ver las pruebas).
   - **Agotaría la reparación:** ese fallo del revisor consumiría otra vez la
     única reparación SQL.
   - **Mitigación, sin medir en real:**
     - la expresión puede ser corta (la parte decisiva) y una sola línea
       basta;
     - el cotejo ignora los espacios;
     - el revisor ve las líneas numeradas.
2. **Depende del modelo.** No se ha comprobado que el revisor real rellene
   `code` correctamente.
3. **El fragmento es la expresión citada, no las líneas.** La comprobación de
   columnas de aplicabilidad vuelve a depender de que `code` contenga la
   columna, como antes de la revisión 7.
4. **E6 sigue parcialmente resuelto:** I4, ramas explícitas y validación real;
   0 casos sin agente en la base activa.

## Archivos

- `REVISION_8.diff`: diff aislado frente al estado de la revisión 7
  (validador, `soporte_citas_sql.py`, `verificar_cobertura_formulas.py`,
  `verificar_evidencia_criterios_sql.py` y
  `verificar_evidencia_revisor_sla.py`).
- `reproduccion.txt`: contraejemplo con el validador de la revisión 7
  reconstruido, frente a la revisión 8.
- `regresion.txt`.
