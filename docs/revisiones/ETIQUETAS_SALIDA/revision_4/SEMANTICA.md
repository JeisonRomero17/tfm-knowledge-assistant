# E6 I3: semántica exacta de la expresión aceptada

Expresión (revisión 4):

```sql
CASE WHEN c.assigned_agent_id IS NULL THEN 'Sin asignar' ELSE a.agent_name END
… FROM support.cases c LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id
```

## Resultado por caso (comprobado con datos)

| # | Caso | Resultado | Proyección directa `a.agent_name` | `COALESCE(a.agent_name, 'Sin asignar')` |
|---|---|---|---|---|
| 1 | Clave NULL | `'Sin asignar'` | NULL | `'Sin asignar'` |
| 2 | Clave no nula, fila relacionada, nombre informado | el nombre | el nombre | el nombre |
| 3 | Clave no nula, fila relacionada, nombre NULL | **NULL** | NULL | `'Sin asignar'` |
| 4 | Clave no nula sin fila relacionada | **NULL** | NULL | `'Sin asignar'` |

- **La etiqueta marca exactamente la clave NULL.** La expresión solo
  difiere de proyectar `a.agent_name` en el caso 1.
- **Clave NULL no equivale a "sin fila relacionada".** El caso 4 tampoco
  tiene fila relacionada y recibe NULL, no la etiqueta. Una igualdad en el
  `JOIN` no impide ese caso.
- **`COALESCE` tiene otra semántica:** etiqueta también los casos 3 y 4. Una
  consulta con `COALESCE` no ejercita la ruta de I3.
- **Agrupación** (forma registrada, `GROUP BY c.assigned_agent_id,
  a.agent_name`): los cuatro casos quedan en grupos separados, y los casos 3
  y 4 son dos grupos con etiqueta NULL.

## Pruebas (`verificar_ausencia_relacion.py`, `AbsenceLabelSemanticsTests`, 4 pruebas)

SQLite en memoria con una fila por caso (agentes `2='Ana'` y `3=NULL`;
casos con claves `NULL`, `2`, `3` y `9`).

| Prueba | Qué ejecuta | Resultado |
|---|---|---|
| `test_listing_marks_only_the_null_key` | Listado aceptado por la barrera, frente a la proyección directa y a `COALESCE` | Tabla anterior: ok |
| `test_recorded_grouping_keeps_the_four_cases_apart` | `GROUP_SQL` registrado (`verificar_salida_derivada`) | `('Sin asignar',1)`, `('Ana',1)`, `(NULL,1)`, `(NULL,1)`: ok |
| `test_validated_query_result` | El SQL que `SQLService._execute_checked` envía a la base, con criterio documental | Casos 1–4 según la tabla: ok |
| `test_repaired_query_result` | El SQL que `SQLService.ask` ejecuta tras la reparación explícita compilada | Casos 1–4 según la tabla; banda sin regla (`ELSE NULL`) y registro bajo el objetivo excluidos: ok |

**Prueba ya existente, que no se duplica:**
`verificar_identidad_agrupacion.py`, `test_counterexample_equal_totals_hide_merged_entities`.

- Ejecuta en SQLite una agrupación con clave nula y agentes homónimos (casos
  1 y 2).
- No cubre el nombre nulo ni la clave sin fila relacionada.
- Sigue pasando.

**Resultados:** 939 de 939 (`regresion.txt`).

**Límite:** las consultas se ejecutan en SQLite, no en PostgreSQL. La
expresión solo usa SQL estándar (`LEFT JOIN`, igualdad con NULL, `CASE`,
`GROUP BY`), con la misma lógica de tres valores en ambos motores.

## Restricción real en `support.cases` (metadatos de la base activa)

`metadatos_fk_support.json`, obtenido con `herramientas/metadatos_fk_lectura.py`:

- sesión `READ ONLY`;
- solo catálogo y un recuento agregado;
- sin filas, DDL ni DML;
- PostgreSQL 17.11.

| Metadato | Valor | Qué acredita |
|---|---|---|
| FK `cases_assigned_agent_id_fkey` | `FOREIGN KEY (assigned_agent_id) REFERENCES support.agents(agent_id)`, `validated=true`, no diferible, `MATCH SIMPLE`, `ON DELETE/UPDATE NO ACTION` | Una clave no nula debe existir en `support.agents`. Validada: también las filas anteriores. |
| Disparadores de la FK | 4, estado `O` (habilitados) | La FK se aplica |
| `support.agents.agent_id` | `PRIMARY KEY`, NOT NULL | La fila relacionada es única |
| `support.agents.agent_name` | NOT NULL | Impide el caso 3 |
| `support.cases.assigned_agent_id` | admite NULL | El caso 1 es posible |
| Recuentos actuales (observación, no restricción) | caso 1: **0**, caso 2: 40, caso 3: 0, caso 4: 0 | — |

### Conclusiones

- **En `support.cases`**, los casos 3 y 4 no pueden darse mientras la FK siga
  validada y aplicada y `agent_name` sea NOT NULL. Ahí, "Sin asignar" equivale
  a "sin agente".
- **No es una propiedad de la expresión.** La barrera no consulta estos
  metadatos ni los exige. Con otra relación sin FK validada, o con
  disparadores deshabilitados (por ejemplo, `session_replication_role =
  replica`), el caso 4 es posible y da NULL.
- **Hoy no hay casos sin agente** en la base activa. Una validación real
  ejercitará la ruta de la barrera, pero el resultado no mostrará la
  etiqueta.
