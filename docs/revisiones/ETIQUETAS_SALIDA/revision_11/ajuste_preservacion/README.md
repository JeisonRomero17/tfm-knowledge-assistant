# E6, revisión 11 · ajuste: preservación de las filas sin relación

Estado a 2026-10-29: **corregido; probado localmente**. Sin validación real ni
llamadas de pago.

## Defecto

`keeps_unmatched_rows` se derivaba solo de `kind.startswith('left')`. Eso
acredita la preservación **en la operación JOIN**, no en el resultado final: un
`WHERE` posterior sobre la tabla unida (por ejemplo, `a.agent_name <> 'x'`)
elimina las filas sin relación, porque una comparación con NULL nunca es TRUE.

## Corrección

`keeps_unmatched_rows` se sustituye por dos hechos:

| Hecho | Significado |
|---|---|
| `keeps_unmatched_in_join` | La operación es un `LEFT JOIN`, así que conserva las filas sin relación en ese punto. |
| `keeps_unmatched_in_result` | Las filas siguen en el resultado final: `true` si se demuestra, `false` si se eliminan con seguridad, `null` si no se puede demostrar. |

**Cómo se determina `keeps_unmatched_in_result`** (`_unmatched_in_result`).
Para un `JOIN` interno es `false`. Para un `LEFT JOIN`:

1. **Unión posterior:** si una unión interna posterior menciona el alias en su
   `ON`, es `false`. *Corregido en `../ajuste_union_posterior/`:* ahora solo es
   `false` si el `ON` es una comparación simple sobre una columna del alias; en
   cualquier otro caso, `null`.
2. **Cláusulas no soportadas:** con `HAVING`, `LIMIT`, `OFFSET`, `FETCH` o una
   operación de conjuntos en el nivel principal, es `null`.
3. **Sin `WHERE` principal:** `true`.
4. **`OR` al nivel del `WHERE`:** si el `WHERE` menciona el alias, es `null`; si
   no lo menciona, `true`.
5. **Cada conjunción del `WHERE`:**
   - sin referencia al alias: las conserva, porque no distingue filas con y
     sin relación;
   - con una disyunción `alias.col IS NULL`: las conserva;
   - `alias.col IS NOT NULL` o una comparación simple
     `alias.col <op> …` (`=`, `<>`, `<`, `>`, `LIKE`, `IN`, `BETWEEN`):
     las elimina;
   - cualquier otra forma (`COALESCE`, `CASE`, funciones, subconsultas):
     `null`.

   Resultado: `false` si alguna conjunción las elimina; `null` si alguna no se
   puede demostrar; `true` en otro caso.

**El analizador no se amplía a SQL arbitrario:** lo no soportado es `null`.

**Descripción para el revisor** (`OPERATION_REVIEW_PROMPT`):

- `keeps_unmatched_in_join` indica **solo** la operación JOIN;
- `keeps_unmatched_in_result` indica el resultado final tras `WHERE`, uniones
  posteriores, `HAVING` y `LIMIT`; con `null`, lo comprueba el revisor.

## Pruebas (`verificar_hechos_operacion.py`, `UnmatchedRowsFactsTests`; 7 pruebas)

Cada hecho `true` o `false` se contrasta además en SQLite: el caso sin agente
llega, o no, al resultado.

| # | Caso | Hecho en el resultado | SQLite |
|---|---|---|---|
| 1 | `LEFT JOIN` sin filtro posterior | `true` | El caso sin agente está |
| 2 | `WHERE` sobre la tabla derecha (`a.agent_name <> 'x'`, `a.agent_id IS NOT NULL`, `… AND a.agent_name = 'Ana'`) | `false` | No está |
| 3 | Condición que admite NULL (`a.agent_name <> 'x' OR a.agent_id IS NULL`, combinada con `AND`), o un filtro solo sobre la tabla izquierda | `true` | Está |
| 4 | Candidato real reparado (`WHERE oc.is_overdue`, lado izquierdo) | `true` | Está |
| — | `COALESCE`, `OR` al nivel del `WHERE`, `EXISTS`, `LIMIT`, `HAVING` | `null` | — |
| — | `JOIN` interno posterior sobre el alias | `false` (en el JOIN, `true`) | — |
| — | Descripción del revisor | Separa ambas garantías y no menciona el campo antiguo | — |

**Ajustes de dos pruebas propias de la revisión 11:** el candidato registrado y
el `JOIN` interno usan ahora los campos nuevos, con los mismos valores. Ningún
rechazo anterior cambia.

## Resultados

| Estado | Resultado |
|---|---|
| Anterior al ajuste (reconstruido; copia con backend, scripts, suites, frontend y el registro de la revisión 10) | 1002 de 1002 (`estado_anterior.txt`) |
| Con el ajuste | **1009 de 1009**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos (`regresion.txt`) |

`AJUSTE.diff`: módulo de hechos, descripción del revisor y suite.

## Límites

- **El análisis es conservador:** solo comparaciones simples sobre una columna
  del alias. Muchas formas equivalentes quedan como `null`.
- **Lo que significa `true`:** que las filas sin relación no se eliminan por
  ser sin relación. Un filtro sobre la tabla izquierda puede eliminar algunas,
  igual que a las demás.
- **Siguen igual:** el resto de P1–P3 y sus límites
  (`../README.md`), la falta de validación real y que las pruebas con
  revisores simulados no demuestran el juicio del LLM real.
