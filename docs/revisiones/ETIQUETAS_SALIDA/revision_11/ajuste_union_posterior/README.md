# E6, revisión 11 · ajuste: unión interna posterior sobre el alias

Estado a 2026-10-29: **corregido; probado localmente**. Sin validación real ni
llamadas de pago. E6 sigue sin validación real completa.

Origen: `../ajuste_preservacion/README.md`, regla 1 («si una unión interna
posterior menciona el alias en su `ON`, es `false`»).

## Defecto

Mencionar el alias no demuestra que la unión elimine las filas sin relación.
Contraejemplo:

```sql
… LEFT JOIN support.agents a ON a.agent_id = c.assigned_agent_id
  JOIN support.audit u ON u.assigned_agent_id = a.agent_id OR a.agent_id IS NULL
```

En una fila sin agente, `a.agent_id IS NULL` es TRUE, así que el `ON` la deja
pasar. Aun así, el hecho decía `false`.

## Corrección (sin ampliar el analizador)

Nueva función `_rejects_null_simple(condition, alias)`. Para una unión interna
posterior cuyo `ON` menciona el alias:

- **`false`, solo si el rechazo de NULL está demostrado.** El `ON` completo
  (sin `AND` ni `OR`) es una sola comparación `=`, `<>`, `!=`, `<`, `>`, `<=`
  o `>=` entre columnas o literales simples, con una columna del alias en
  cualquiera de los dos lados; o bien es `alias.col IS NOT NULL`. Con NULL,
  esa comparación nunca es TRUE.
- **`null` en cualquier otro caso:** condiciones compuestas (`OR`, `AND`),
  funciones, `CASE`, etc.
  - Ese `null` se mantiene aunque el `WHERE` no tenga nada que objetar.
  - Un `false` del `WHERE` sigue ganando, porque basta una cláusula que elimine
    las filas.

El resto de las reglas de `../ajuste_preservacion/` no cambia.

**Descripción del revisor** (`OPERATION_REVIEW_PROMPT`):

- `true` acredita **solo** que las filas no se eliminan por carecer de relación.
  Un filtro sobre la tabla izquierda puede eliminar algunas, como a las demás
  filas; `true` no significa que sobrevivan a cualquier filtro.
- `false` significa que se eliminan por carecer de relación.

## Pruebas (`verificar_hechos_operacion.py`, `UnmatchedRowsFactsTests`; +2)

Las dos pruebas nuevas crean `support.audit` en la base SQLite de la prueba con
las filas (1, 1) y (2, 4), y ejecutan el SQL.

| Caso | Hecho | SQLite |
|---|---|---|
| `JOIN … ON u.assigned_agent_id = a.agent_id OR a.agent_id IS NULL` (contraejemplo) | `null` | El caso sin agente **está** |
| `JOIN … ON u.assigned_agent_id = a.agent_id` (igualdad simple) | `false` | No está; claves `{1, 4}` |

- **Pruebas existentes:** se conservan sin cambiar ninguna expectativa.
  `test_later_inner_join_on_the_alias_removes_them` (columna del alias a la
  derecha) sigue dando `false`.
- **Prueba de la descripción:** se amplía con las dos frases nuevas, y las
  comprobaciones anteriores se mantienen.
- **Con la lógica anterior** (`_rejects_null_simple` forzado a `True`), el
  contraejemplo falla (`False is not None`) y las otras dos pasan.

## Resultados

| Estado | Resultado |
|---|---|
| Anterior al ajuste (reconstruido con una copia de backend, scripts, suites, frontend y el registro de la revisión 10) | 1009 de 1009 (`estado_anterior.txt`) |
| Con el ajuste | **1011 de 1011**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos (`regresion.txt`) |

`AJUSTE.diff`: módulo de hechos, descripción del revisor y suite.

## Límites

- **El análisis sigue siendo conservador.** Formas que también rechazan NULL
  quedan como `null`, por ejemplo `ON a.x = u.y AND u.z = 1`, `a.x + 0 = u.y`,
  literales negativos o `IN`/`LIKE` en el `ON`.
- **Siguen igual:** el resto de límites de `../ajuste_preservacion/` y de
  `../README.md`, la falta de validación real, y que los revisores simulados
  no demuestran el juicio del LLM real.
