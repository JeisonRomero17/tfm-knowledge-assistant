# E6, revisión 13: diagnóstico de la ejecución real `c7e2c0b7f2df` (documentación v6)

Estado a 2026-10-29: **ejecución real fallida**. Este documento contiene el
diagnóstico y una propuesta.

- No hay cambios de producción, llamadas al LLM ni repetición de la consulta.
- **E6:** sin validación real completa.
- **Herramienta:** `herramientas/diagnostico_c7e2c0b7f2df.py`, con su salida en
  `herramientas/diagnostico.json`.
  - Los revisores son simulados con la salida registrada, y las validaciones
    son las de producción.
  - Las secciones 2 y 4 ejecutan SQL en PostgreSQL en solo lectura.
- **Reconstrucción exacta:** los dos candidatos reconstruidos tienen el mismo
  identificador que en el registro (`sql-94e38146ec703f2e` y
  `sql-b75de2375d6aef45`). La evidencia documental son los tres fragmentos v6
  indexados, con el mismo texto que en el registro.

**La ejecución:**

- La respuesta fue `success` con `partial_tool_failure`. El paso SQL falló y
  solo se respondió la parte documental.
- Plan de salida: `none_by_interpretation` (Q3), efectivo con
  `basis=llm_interpretation`. El revisor no planteó ningún defecto de orden.
- Identidad (Q2): `preserved=true`, sin contradicción que resolver.

## 1. Evidencias rechazadas (validaciones de producción, sin flexibilizar)

| Cita | Qué escribió el revisor | Validación que la rechaza | Resultado |
|---|---|---|---|
| `sql_lines` de aplicabilidad (`sla_rule`) | Líneas 10–18 con `code` = `WHERE c.priority = 'HIGH'` seguido de `AND ( CASE … ) > 8`. **Omite la línea 11** (`AND c.status IN ('OPEN', 'IN_PROGRESS', 'CLOSED')`) | `resolve_sql_refs`, porque el `code` debe ser una secuencia contigua de lexemas del candidato dentro de las líneas citadas | «la expresión citada no aparece como código en las líneas 10-18» → **«Aplicabilidad documental sin evidencia literal verificable para sla_rule»** |
| Citas documentales de `missing_data` | «Para **casos abiertos** ( OPEN o IN_PROGRESS ) son necesarias…» y «Para **casos cerrados** ( CLOSED ) son necesarias…». El texto publicado dice «Para **un caso abierto**…» y «Para **un caso cerrado**…». **Son dos citas alteradas**, no una: el revisor mezcló la redacción de R2/R3 con la nueva | `has_documentary_quote` (política `DOCUMENT` de `literal_quote_service`), que no admite paráfrasis | Ambas son `false`; la primera cita de ese aspecto es literal. Sus `sql_lines` (14–15) sí son válidas → **«Comportamiento documental sin evidencia verificable para sla_rule/missing_data»** |

**Comprobaciones:**

- Las cuatro citas documentales de aplicabilidad son literales. El único
  defecto de ese aspecto es la referencia SQL.
- Como **diagnóstico**, no para aceptarla: la misma referencia con la línea 11
  incluida se resolvería.
- **Recorrido de producción con la salida registrada:**
  `validate_sql_semantics` → revisión de criterios → `validate_sql_operation`.
  Se hacen las 2 llamadas y se reproduce **el mismo error** del registro.

**Conclusión:** las dos causas del rechazo son **errores de copia del
revisor**, no defectos del SQL. La literalidad funcionó como debía.

## 2. Falso positivo semántico: `inconsistent_data = verified`

**Qué afirma el revisor:** marcó `inconsistent_data` como `verified`. Cita frases
generales («no se corrigen», «quedan fuera de ambos recuentos») y el `CASE`
completo. No cita **ningún código** que excluya los cierres o creaciones
futuros de casos CLOSED.

**Prueba ejecutada en PostgreSQL** (solo lectura):

- el predicado `WHERE` literal del candidato reparado se evalúa sobre las 30
  filas de la matriz aprobada (filas `VALUES`);
- `CURRENT_TIMESTAMP` se sustituye por `T` = 2026-10-29 12:00 UTC;
- el resultado se compara con la referencia v6 (`../revision_12/referencia_v6/`).

**Desacuerdos con la sesión en UTC**, que es la de producción:

| Caso | Datos | Referencia v6 | Candidato |
|---|---|---|---|
| E17 | CLOSED, creado T−2 h, cerrado T+10 h | Indeterminado (cierre posterior al instante) | **Lo cuenta como incumplido** (12 h) |
| E18 | CLOSED, creado T+1 h, cerrado T+20 h | Indeterminado (creación y cierre futuros) | **Lo cuenta como incumplido** (19 h) |
| L4 | CLOSED, T−8 h → T + 1 µs | Indeterminado | **Lo cuenta como incumplido** |

**Coincidencias en los otros 27 casos:**

- las duraciones negativas no se cuentan (E15, E16, E19);
- los estados sin regla quedan fuera (E20–E23);
- `closed_at` se ignora en los abiertos (E10–E12, L1);
- los límites de precisión se cumplen (E2, E3, E25).

**Dependencia de la zona de la sesión:** el candidato no interpreta las fechas
en UTC de forma explícita, sino que depende de la zona de la sesión.

- Con `TimeZone = America/Lima`, además fallan E7, E25 y L1, porque los
  abiertos se desplazan 5 h.
- En producción la sesión es `Etc/UTC`, así que hoy no altera el resultado.
- Aun así, no cumple la regla publicada («se interpretan en UTC») con
  independencia de la sesión.

**Datos actuales** (el candidato se ejecuta con `execute_read_only_sql`, solo
lectura):

- da 10 incumplidos (Luis Mendoza 4, Diego Salazar 3, José Castro 3), igual que
  la referencia v6;
- coincide **solo porque hoy no hay casos en E17/E18/L4**. Esa coincidencia no
  acredita el SQL;
- **el desacuerdo se conserva.**

## 3. Recorrido de reparación

**Qué recibió la única reparación:** con el primer candidato (alias
`agent_name` reutilizado en `ORDER BY`), `validate_sql_semantics`:

1. evaluó la barrera estructural, que es determinista y lo rechazó;
2. hizo **una** llamada, la revisión de criterios, «para no ocultar la barrera
   con el mismo número de llamadas»;
3. lanzó el error.

`validate_sql_operation` **no llegó a ejecutarse**, así que la revisión
documental (fórmula, `missing_data`, `inconsistent_data`) no se hizo sobre el
primer candidato. La petición de reparación solo contenía el defecto del alias
(reproducido: llamadas = `[SQLCriteriaReview]`).

**Consecuencia:** con la organización actual, un defecto estructural determinista
consume la única reparación sin que los defectos documentales lleguen a
conocerse. Además, aquí ni siquiera se habrían comunicado los defectos reales:

- la revisión documental del segundo candidato marcó `inconsistent_data` como
  verificado (falso positivo, sección 2);
- falló solo por errores de copia (sección 1).

**El fallo ocurrió por una razón distinta del defecto real.**

## 4. Propuesta de corrección general y acotada (no implementada)

**Objetivo:** que se compruebe **cada condición documental aplicable** contra el
SQL, con evidencia verificable por las dos partes, y que los defectos lleguen
juntos a la única reparación.

**Restricciones:**

- sin reglas de Cobalto en el código;
- sin aceptar SQL porque coincida con los datos actuales;
- sin reintentos ni reparaciones adicionales.

### P1. Condiciones documentales enumeradas, una por elemento (sin llamadas nuevas)

**Contrato nuevo:** en `formula_checks` de `missing_data` e `inconsistent_data`,
el revisor deja de dar un veredicto global y devuelve
`conditions: [{document_ref, status, sql_lines}]`:

- **una entrada por condición documental**, por ejemplo cada situación de la
  lista de fechas inconsistentes, cada fecha necesaria o la regla de zona;
- `status`: `implemented` (exige `sql_lines` que resuelvan al código que la
  implementa), `not_implemented` (rechaza el aspecto) o `not_applicable`
  (exige un motivo y no puede aplicarse a una condición de la selección
  vigente).

**Qué hace el backend:**

- comprueba la cita y las referencias como hoy;
- el aspecto solo es `verified` si **todas** sus condiciones están
  `implemented` o `not_applicable`.

**Qué cambia en este caso:** el revisor ya no puede verificar «fechas
inconsistentes» sin señalar el código que excluye un cierre posterior al
instante. Si no existe, debe declararlo `not_implemented`, y ese defecto real
llegaría a la reparación.

**Límite:** la **completitud** de la enumeración sigue dependiendo del modelo.
Mitigación: cuando la documentación declare una lista exhaustiva, el revisor
cita el pasaje completo de la lista. El backend comprueba que las condiciones
enumeradas **cubren el pasaje entero**, uniendo sus citas y comprobando que no
queda texto del pasaje sin cubrir.

Es una comprobación textual de cobertura, sin conocimiento del negocio.

### P2. Citas documentales por referencia, como `sql_lines` (sin flexibilizar la literalidad)

**Contrato nuevo:** las evidencias documentales se presentan al revisor
divididas en frases numeradas por fragmento: `evidence_id` y número de frase.
El revisor cita `document_ref = {evidence_id, sentence_from, sentence_to}`, y el
backend reconstruye el texto exacto.

**Qué resuelve:**

- se eliminan los errores de copia como los de `missing_data`, y la cita sigue
  siendo literal por construcción;
- una referencia inválida (fragmento o frase inexistente) se rechaza.

**Coste:** cambian los formatos de las revisiones documentales y sus pruebas.
Es un cambio análogo al de la revisión 7.

### P3. Referencias SQL no contiguas

**El problema:** la regla actual exige que `code` sea una secuencia contigua
dentro de las líneas citadas.

**La solución propuesta:** que el revisor cite **una referencia por cada
fragmento contiguo**, lo que el formato ya admite con varias `sql_lines`, y
reforzarlo en la pauta, en lugar de omitir líneas intermedias.

**Lo que no cambia:** el resolvedor sigue igual y no se acepta código no
contiguo dentro de una referencia.

**Alternativa:** permitir `code` vacío para significar «todo el código de las
líneas citadas», que también es literal. Es más débil como prueba de qué
expresión se usa.

### P4. Todos los defectos en la única reparación

**Problema:** hoy, un rechazo determinista del primer candidato impide la
revisión documental. Opciones:

| Opción | Llamadas | Efecto |
|---|---|---|
| **P4a** (recomendada): si el **único** rechazo del primer candidato es de la barrera determinista, se ejecuta la revisión de operación (documental) **en lugar de** la revisión de criterios, cuyo resultado no se usa | **Igual que hoy** en esa vía (una llamada antes de la reparación) | La reparación recibe el defecto estructural y los defectos documentales con su evidencia. Contrapartida: los defectos de cobertura de criterios del primer candidato no se conocen hasta el segundo, aunque el segundo sí pasa por las dos revisiones |
| P4b: se ejecutan las dos revisiones siempre | **+1 llamada** en la vía con rechazo | Comunicación completa; contradice «sin llamadas nuevas» |
| P4c: se mantiene el orden actual | Igual | Un defecto estructural sigue consumiendo la reparación a ciegas |

### P5. Zona horaria explícita (se cubre con P1)

La regla publicada «se interpretan en UTC» es una condición documental más.
Con P1, el revisor tendría que señalar el código que la aplica, por ejemplo
`AT TIME ZONE 'UTC'`, o declararla `not_implemented`.

No se añade una regla de zona horaria en el código.

**Orden sugerido y efecto esperado:**

- **P2 y P3** eliminan las dos causas de esta ejecución, que son errores de
  copia.
- **P1** convierte el falso positivo en un defecto comunicable.
- **P4a** hace que ese defecto llegue a la única reparación cuando el primer
  candidato falla por estructura.

**Ninguna garantiza que el LLM real enumere todas las condiciones.** La
cobertura del pasaje (P1) solo lo garantiza cuando el revisor cita la lista
completa.

## 5. Qué está probado y qué depende del modelo

| Tipo | Qué acredita |
|---|---|
| **Pruebas de SQL** (PostgreSQL, solo lectura) | El candidato reparado cuenta como incumplidos E17, E18 y L4, que la documentación v6 deja indeterminados. Depende de la zona de la sesión (E7, E25 y L1 cambian con otra zona). Coincide con la referencia en los datos actuales (10: 4/3/3) solo porque no hay casos de esos tipos |
| **Revisores simulados** (salida registrada y validadores de producción) | Las dos citas rechazadas y la validación exacta que rechaza cada una. El rechazo final se reproduce idéntico. El primer candidato solo pasa por la revisión de criterios, y la reparación solo recibe el defecto del alias |
| **Depende del modelo real** | Que el revisor enumere todas las condiciones (P1), cite por referencia sin errores (P2) y no vuelva a dar un falso positivo. Que el generador corrija las exclusiones al recibirlas en la reparación. Nada de esto se ha comprobado |

## 6. Límites vigentes

- **Q2, Q3 y Q4** no intervinieron en esta ejecución: no hubo contradicciones
  de identidad, orden ni datos ausentes que resolver.
- **Siguen pendientes:**
  - la copia de `code`, que reaparece y P3 aborda;
  - el modo coherente pero semánticamente incorrecto;
  - P4 (`ELSE FALSE`);
  - el troceado que separa la frase introductoria de la lista de
    inconsistencias.
