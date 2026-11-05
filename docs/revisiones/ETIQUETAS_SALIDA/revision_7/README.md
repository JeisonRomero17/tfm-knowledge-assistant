# E6, revisión 7: citas SQL de los revisores por referencia a líneas (opción A)

Estado a 2026-10-29: **implementado; probado localmente**.

- E6 **no** está validado en real.
- No se ha repetido la consulta.
- No hubo llamadas de pago ni cambios en `.env` ni en la base activa.

## Motivo

En la segunda validación real (`../revision_6/`), la revisión LLM de criterios
copió `END > INTERVAL '8 hours'` cuando el candidato tenía
`END\n  ) > INTERVAL '8 hours'`. La cita copiada no era literal, el criterio
no se acreditó y se gastó la única reparación SQL en un defecto del revisor.

## Contrato nuevo

### Lo que recibe el revisor

En la revisión de criterios y en la de operación:

- `sql`: el candidato exacto;
- `sql_candidate_id`: `sql-` más 16 hexadecimales del SHA-256 del texto
  completo;
- `sql_lines`: `[{"line": n, "text": …}]`, el candidato partido por `\n` y
  numerado desde 1.

### Lo que devuelve el revisor

Los campos de texto SQL se sustituyen por referencias `SQLLineRef`
(`candidate_id`, `line_from`, `line_to`). Los números son `StrictInt`: se
rechazan las cadenas, los decimales y los booleanos.

| Antes | Ahora |
|---|---|
| `CriterionSQLCheck.sql_fragments` | `sql_lines` |
| `DocumentaryApplicabilityCheck.sql_fragments` | `sql_lines` |
| `FormulaBehaviorCheck.sql_fragments` | `sql_lines` |
| `EntityGroupingCheck.identity_sql_fragments` | `identity_sql_lines` |

### Lo que hace el backend (`resolve_sql_refs`)

Reconstruye cada fragmento con las líneas del **mismo** candidato que validó
y rechaza:

- un `candidate_id` distinto: otro candidato, o una referencia obsoleta tras
  una reparación (el candidato reparado tiene otro texto y otro id);
- una línea fuera de `1..N`, cero, negativa o un rango invertido;
- líneas que solo contienen comentarios;
- una lista vacía, cuando el criterio exige evidencia (la regla de siempre).

### Lo que no cambia

- **Una referencia válida solo acredita la procedencia literal.** No
  demuestra respaldo semántico.
- **Siguen igual:**
  - la cobertura por criterio (`covered`, claves completas);
  - la aplicabilidad documental: modo, citas documentales literales,
    columnas de aplicabilidad presentes en los fragmentos reconstruidos y
    criterios de selección;
  - las fórmulas (cuatro aspectos);
  - la identidad de agrupación;
  - la barrera estructural (`Estructura:`), que se evalúa antes de la
    revisión (revisión 6).
- **Mensajes:**
  - criterios: `Evidencia del revisor: <clave>: evidencia SQL no verificable
    (<motivo>).`;
  - identidad: `Evidencia SQL no verificable de identidad agrupada para …`;
  - fórmulas y aplicabilidad documental: los mensajes de antes.
- **Fuera de alcance:** las citas del usuario, de los documentos y de las
  revisiones de predicados (`document_quotes`, `request_quote`,
  `evidence_quote`, `user_fragment`).

### Instrucciones sustituidas, no añadidas

`CRITERION_REVIEW_PROMPT`, `OPERATION_REVIEW_PROMPT` y el mensaje
`developer` de la revisión de operación pedían "fragmentos literales del
SQL", "sql_fragments LITERALES" e "identity_sql_fragments". Ahora piden
referencias `sql_lines` e `identity_sql_lines` con `candidate_id` igual a
`sql_candidate_id`, y que no se copie texto SQL. No quedan instrucciones de
cita copiada; lo comprueba `LineReferenceContractTests`.

### Presupuesto

- No hay llamadas, reintentos ni reparaciones nuevos.
- `sql_fragment_matches`, con lexemas exactos, se conserva para comparar
  texto SQL en las pruebas y en las herramientas.
- `structured_sql_service` sigue generando sus propias comprobaciones
  internas (`sql_fragments` creadas por el backend, no por un revisor).

## Pruebas

Suite `verificar_evidencia_revisor_sla.py`, reescrita: de 7 a 18 pruebas.

| Grupo | Qué demuestra |
|---|---|
| `RecordedEvidenceTests` | Como texto copiado, solo `END > INTERVAL '8 hours'` deja de ser literal. Con una referencia a sus dos líneas, el backend reconstruye `    END\n  ) > INTERVAL '8 hours'` (con el paréntesis), presente tal cual en el SQL, que no cambia. Los dos candidatos conservan sus defectos estructurales. |
| `RecordedRunTests` | Cada revisor recibe el candidato numerado de su intento, con ids distintos tras la reparación. La secuencia registrada, citando líneas, **ya no falla por la cita**: falla solo por estructura (tres CASE en el intento 1 y dos en el 2). La reparación que aborda todos los defectos se ejecuta conservando selección, etiqueta e identidad. El SQL admitido con citas por línea se ejecuta sin reparación. |
| `LineReferenceValidationTests` | Tipos estrictos (`'3'`, `3.0`, `True`, `None`). Rangos fuera, cero, negativos, invertidos, otro candidato, inventados y una referencia mala entre buenas. Líneas solo de comentario. **Referencias obsoletas del candidato 1 reutilizadas tras la reparación: rechazadas** (`referencia de otro candidato SQL`). Rango fuera en el recorrido completo. |
| `LineReferenceContractTests` | Los esquemas estrictos del SDK no contienen `sql_fragments` y usan `line_from` entero. Los prompts y el mensaje `developer` piden `sql_lines`. La carga útil incluye `sql_candidate_id`. |
| `SLAEvidenceRejectionsKeptTests` | Cita inventada: rechazada. El `ELSE` del SLA se rechaza aunque todas las referencias sean válidas. Una referencia válida con `covered=false` no acredita el criterio. |

### Ajustes de fixtures (12 suites anteriores)

Con `soporte_citas_sql.py` (apoyo de pruebas, no es una suite), cada revisor
simulado cita las líneas del candidato que recibe.

- **Fragmento presente:** se cita con el menor tramo de líneas que lo
  contiene.
- **Fragmento ausente del candidato** (las "citas inventadas" de las pruebas
  de rechazo): se representa como una referencia a otro candidato, que sigue
  rechazándose.

| Suite | Ajuste | Justificación |
|---|---|---|
| `verificar_aplicabilidad_documental` (`op_review`) | Citas por referencia al candidato `sql` (por defecto `GOOD`) | Cambio de contrato |
| `verificar_identidad_agrupacion` (`identity_review`) | Parámetro `sql`; las llamadas que validan otro SQL lo pasan (`espacios_evidencia_sql`, `revision_grupos_empates`, `evidencia_criterios_sql`) | El id depende del candidato |
| `verificar_evidencia_criterios_sql` | 4 pruebas reformuladas | Ver la nota siguiente |
| `verificar_cobertura_formulas` | Cita vacía o inventada → lista vacía o referencia a otro candidato | Mismo rechazo |
| `verificar_retiro_ausente_y_prueba_documental` | Prueba documental citada por líneas del SQL indicado | Cambio de contrato |
| `verificar_esquema_revision_completa`, `verificar_ramas_estructurales`, `verificar_reparacion_explicita`, `verificar_revision_documental_coherente`, `verificar_etiquetas_salida`, `verificar_reparacion_etiqueta_sla` | Los revisores simulados citan líneas del candidato de la petición | Cambio de contrato |

**Pruebas reformuladas en `verificar_evidencia_criterios_sql`:**

- **Espacios y puntuación:** cita por línea, independiente del formato.
- **Citas inventadas:** referencias que no pertenecen al candidato.
- **Código dentro de un comentario:** referencia a líneas solo de comentario,
  que se rechaza.
- **Código dentro de un literal de texto:** **no se conserva** como rechazo
  determinista. Una línea con código y un literal es una referencia válida, y
  su lectura queda en la revisión semántica, como ya ocurría con la cobertura.

### Diff y reconstrucción

- **Diff aislado:** `REVISION_7.diff` (17 archivos: validador, nota de
  `literal_quote_service`, 14 suites y `soporte_citas_sql.py`).
- **Reconstrucción del estado anterior:** se comprobó en una copia temporal.
  **Corrección (revisión 8):** la primera copia no incluía el frontend y dio
  955 de 956 (un error), lo que no es una comparación completa. Repetida con
  `frontend/src/App.tsx`, da 956 de 956 (`reconstruccion_anterior.txt`).

## Resultados (`regresion.txt`)

- **967 de 967**, en la cadena y en todas las clases.
- Ningún nombre de `TestCase` repetido entre suites.

## Alcance y limitaciones

- **No validado en real.** Que el revisor real devuelva referencias correctas
  depende del modelo. Un rango erróneo, aunque esté dentro del candidato, se
  acepta como procedencia: citar líneas que no prueban el criterio solo lo
  detecta la revisión semántica, igual que antes.
- **La línea es la unidad mínima.**
  - Un SQL generado en una sola línea solo admite citarlo entero: la
    procedencia es literal, pero poco precisa.
  - La comprobación de columnas de aplicabilidad busca el nombre en las
    líneas citadas, que pueden contener más que la expresión pertinente.
- **Código dentro de un literal de texto:** el backend ya no lo distingue de
  forma determinista dentro de una línea con código.
- **Coste de un error del revisor:** una referencia inválida sigue
  consumiendo la única reparación SQL (no hay reintentos nuevos). Con
  referencias, el error de copia del texto ya no puede ocurrir; sí puede
  ocurrir un rango mal elegido.
- **Corrección (revisión 8):** esta revisión perdía el rechazo de evidencia
  que presenta como código el contenido de un literal. Lo restituye la
  revisión 8 (`../revision_8/`), con una expresión `code` anclada en lexemas
  del candidato, lo que reintroduce la copia de una expresión corta.
- **Identificador por contenido:** si una reparación devuelve exactamente el
  mismo texto, las referencias del intento anterior siguen siendo válidas,
  porque es el mismo candidato.
- **E6 sigue parcialmente resuelto** (I4, ramas explícitas y validación
  real), con 0 casos sin agente en la base activa.
