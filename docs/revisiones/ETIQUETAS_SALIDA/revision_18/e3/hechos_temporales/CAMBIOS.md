# Modelo configurable de generación/reparación y hechos del instante actual (sin llamadas)

Fecha: 2026-11-01. Cambios en prototype_r18 (sin integrar). Diff: `CAMBIOS.diff` (bases en `base/`, verificadas
por sha256 contra la congelación de la 1.ª E3).

## 1. Modelo de generación y reparación configurable

- `llm_config`: etapa nueva `sql_generation` (`SQL_GENERATION_MODEL`, `SQL_GENERATION_EFFORT`). Sin valores:
  gpt-5.4-mini sin `reasoning`, de modo que las peticiones son las mismas que antes.
- `text_to_sql_service`: solo la llamada final de `generate` y la de `repair` usan esa etapa. La revisión de
  predicados y el plan de salida (dentro de `generate`) y las revisiones de criterios y de operación
  (`generator.model`) conservan gpt-5.4-mini.
- Prueba (`ReglasModeloGeneracionTests`, con las peticiones reales de E3a): por defecto todas las llamadas usan mini
  sin `reasoning`; con Sol medium solo cambian `RelatedSQLGenerationResult` y `EntitySQLGenerationResult`; esfuerzo
  no válido → error.

## 2. Hechos temporales: conversión del instante actual y tipos resultantes

`temporal_context` (producción, `sql_operation_facts_service`) añade, sin veredictos:
- en cada función de instante actual, `conversions`: forma (`AT TIME ZONE`, `timezone()` o ninguna), zona tal como
  está escrita y `result_type` (p. ej. `CURRENT_TIMESTAMP AT TIME ZONE 'UTC'` → `timestamp without time zone`);
- en cada referencia a columna sin zona, `zone` y `result_type` (convertida → `timestamp with time zone`; sin
  convertir → `timestamp without time zone`); `followed_by_at_time_zone` y `zone_applied` conservan su significado;
- `postgresql_rule` explica ambas direcciones de la conversión y que estos hechos no dicen qué zona exige la
  documentación ni si la consulta es correcta.

El prompt del revisor documental describe los nuevos campos y dice que la zona puede fijarse convirtiendo las
columnas o el instante actual: se decide por los tipos de los operandos, no por la presencia de una conversión en
cada columna. No se impone ninguna forma de SQL ni se añade ninguna regla de Cobalto.

**Qué comprueba el backend y qué juzga el revisor.** El backend solo **describe**, de forma determinista, qué se
convierte, con qué zona y con qué tipo resultante. No decide si la zona es la que exige la documentación, si los
operandos comparados o restados son coherentes ni si la consulta es correcta: eso lo sigue juzgando el revisor. La
corrección real solo la acredita el contraste con la referencia independiente (solo lectura).

## 3. Pruebas

- `ReglasInstanteConvertidoTests` (4): los **6 candidatos de Sol guardados** (correctos según el oráculo de la
  comparación) se describen como instante convertido a UTC, de tipo sin zona, frente a columnas sin zona;
  contraejemplos descritos sin veredicto: zona equivocada (`America/Lima`), conversión parcial (un
  `CURRENT_TIMESTAMP` sin convertir), mezcla de columna convertida (con zona) e instante convertido (sin zona), y
  ninguna conversión (SQL 06); las conversiones de columna y `timezone()` de un argumento conservan su significado;
  el prompt no exige conversión por columna.
- `ReglasModeloGeneracionTests` (2). Migración justificada: `R15FactsTests.test_reference_instant_semantics`
  fijaba la forma exacta anterior de `current_time_functions`; ahora compara exactamente los campos anteriores y fija
  además `conversions`.
- **Regresión completa: 1233 pruebas, 1196 aprobadas, 37 archivadas, 0 fallidas.** Mutantes de producción **8/8**
  (`mutantes_resultado.txt`: modelo fijo en generación y en reparación, instante sin conversión, tipo resultante sin
  cambio, zona sin texto, prompt que exige conversión por columna, y los dos de `timezone()` anteriores).
- `prueba_e2_offline.py` 17/17; `prueba_e3_offline.py` 9/9. `prueba_continuacion_offline.py` ahora se niega (el
  código ya no es el de `congelado_2`): es su guarda; la continuación de E2 ya se ejecutó y no se repite.

## 4. Contraste de solo lectura de los contraejemplos (`contrastar.py` → `contraste.json`)

| Caso | Hechos (instante actual) | Referencia independiente v6 |
|---|---|---|
| candidato de Sol guardado | `AT TIME ZONE 'UTC'` → sin zona (3) | correcto |
| zona equivocada | `AT TIME ZONE 'America/Lima'` → sin zona | **incorrecto** (también en UTC) |
| mezcla con y sin zona | instante → sin zona; una columna → con zona | **incorrecto** (L4, K1) |
| sin conversión | sin convertir → con zona (frente a columnas sin zona) | **incorrecto** (Lima) |
| conversión parcial | 1 sin convertir, 2 convertidos | correcto **para esta pregunta**: la comparación sin convertir (`created_at <= ahora`) solo afecta a casos que no pueden incumplir, y la salida solo cuenta incumplidos; no prueba robustez |

Los hechos describen igual los cinco casos (sin veredicto); solo el contraste distingue los incorrectos.
