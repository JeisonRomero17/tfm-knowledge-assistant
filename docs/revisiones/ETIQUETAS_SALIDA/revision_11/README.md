# E6, revisión 11: hechos deterministas para la revisión de operación (P1–P3)

Estado a 2026-10-29: **implementado; probado localmente**.

- **Sin validación real.** La consulta no se ha repetido.
- **E6:** sin validación real completa.
- No hubo llamadas de pago, cambios en `.env` ni escrituras en la base activa.

Origen: `../revision_10/README.md`. En la ejecución `16d17b837188`, la revisión
de operación rechazó un candidato correcto para la operación con falsos
positivos.

## Diseño

Un módulo nuevo, `backend/app/services/sql_operation_facts_service.py`, calcula
hechos **deterministas** sobre el SQL candidato.
`validate_sql_operation` los añade al contrato de la revisión de operación
(`verified_facts`).

- **Los hechos no deciden ni anulan al revisor.** Un `preserved=false`, un
  aspecto `rejected` o un error del revisor siguen rechazando.
- **Lo no soportado no se adivina:** produce `status=unknown` con su motivo.
- **Un fallo del análisis nunca bloquea** la revisión: también se registra
  como `unknown`.

### P1. `grouping_identity`: linaje, relación autorizada y cardinalidad

**Linaje de cada columna del `GROUP BY` principal hasta su columna base,** solo
por proyecciones directas:

- una columna de una tabla autorizada;
- o una columna proyectada **sin transformar** por un CTE de un nivel sobre
  una sola tabla, sin `JOIN`, agregación, `DISTINCT`, `UNION`, `LIMIT` ni
  `OFFSET` (`via`).

**Relación autorizada:**

- si la columna base es una FK del esquema, o la columna referenciada por
  una, el hecho da la entidad (`references`, `entity`);
- `status=verified` solo si alguna columna de agrupación queda así
  acreditada.

**Cardinalidad de cada `JOIN` principal:**

- `to_one` si la igualdad única del `ON` coincide con una FK cuyo lado
  referenciado es la relación unida (no multiplica filas);
- `to_many` si es al revés;
- `unknown` en cualquier otro caso (condiciones compuestas u otras
  columnas);
- `joins_multiply_rows` lo resume;
- `keeps_unmatched_in_join` indica si la operación `JOIN` conserva las filas
  sin relación (`LEFT`), y `keeps_unmatched_in_result`, si siguen en el
  resultado final (`true`, `false` o `null`, no demostrado). Este segundo hecho
  sustituye a `keeps_unmatched_rows`, que solo miraba el tipo de `JOIN`; ver
  `ajuste_preservacion/` y, para las uniones internas posteriores,
  `ajuste_union_posterior/`.

**Construcciones sin soporte (`unknown`):** subconsultas en `FROM`, comas,
`CROSS`, `FULL`, `RIGHT` o `NATURAL JOIN`, `WITH RECURSIVE`, relaciones no
autorizadas y CTE con columnas declaradas.

**Pauta del revisor:** con `status=verified`, no puede afirmar que la clave no
forma la partición. Con `unknown`, `to_many` o cardinalidad `unknown`, lo
comprueba él.

### P2. `ordering_context`: agrupar no es ordenar

- **Qué registra:** `order_by` y `row_selecting_clauses` (`LIMIT`, `OFFSET`,
  `FETCH`, `DISTINCT ON`, también anidados).
- **`presentation_only`:** solo es cierto si hay `ORDER BY` y ninguna cláusula
  selecciona filas según el orden.
- **Pauta del revisor** (`ORDENACIÓN Y EMPATES`):
  - «por cada agente» es agrupación;
  - sin un orden pedido y con `presentation_only`, un `ORDER BY` sobre
    columnas de salida o de agrupación no se rechaza;
  - con cláusulas que seleccionan filas, hay que comprobar su efecto.
- **Lo que no cambia:** la exigencia de respetar un orden solicitado.

### P3. `filter_contexts`: FALSE/NULL solo en un filtro positivo

- **Ámbito:** cada `CASE` booleano con residuo `FALSE` o `NULL`.
- **Cuándo es `positive_filter`:** solo si **todos** sus usos son una
  conjunción de un `WHERE`, a la misma profundidad, en un `WHERE` sin `OR` a
  ese nivel, con forma `expr` o `expr IS TRUE`. Vale tanto en línea como a
  través del alias proyectado por un CTE.
- **Cuándo es `other`:** cualquier otra forma, incluidas `NOT`, `IS NOT FALSE`,
  `IS FALSE`, `OR`, la proyección del valor, `CASE` o `SUM` sobre él, y un
  alias sin uso.
- **Pauta del revisor (`formula_checks`):**
  - la equivalencia FALSE/NULL vale solo con `positive_filter`;
  - en `NOT`, clasificación, proyección o cálculos derivados, distingue
    indeterminado de falso;
  - comprueba que ningún caso con fechas ausentes o inconsistentes pueda dar
    TRUE.

Ninguna pauta anterior se ha retirado ni contradicho; las nuevas frases
remiten a los hechos.

## Pruebas (`verificar_hechos_operacion.py`, nueva hoja; 16 pruebas)

| Grupo | Casos |
|---|---|
| Identidad (P1) | Candidato registrado: clave a través del CTE, FK, `JOIN` `to_one` y sin multiplicación. Clave directa. **Desconocido:** solo el nombre, clave transformada (`COALESCE`), CTE con `JOIN`, columna homónima sin FK, CTE con agregación, subconsulta, comas y tabla no autorizada. **Cardinalidad:** `to_one`, `to_many`, `ON` compuesto y otra columna. **`JOIN` que duplica** (`case_events`): en SQLite los conteos pasan de 1 a 2 y el hecho lo marca. **`JOIN` interno:** pierde el caso sin agente y el hecho lo marca. **Homónimos y agente llamado «Sin asignar»:** grupos separados por clave y conteos iguales a la regla documental, con etiquetas visibles repetidas. **El rechazo registrado del revisor (`preserved=false`) se mantiene**, aunque el contrato que recibe lleva `grouping_identity` verificado. |
| Ordenación (P2) | `presentation_only` sin `LIMIT`. No es solo presentación con `LIMIT`, `OFFSET`, `FETCH`, `DISTINCT ON` o un `LIMIT` anidado. Sin `ORDER BY`. En SQLite, el orden cambia las filas seleccionadas **solo** con `LIMIT`. |
| Filtro (P3) | 13 contextos (3 `positive_filter`, 10 `other`). Con datos: el filtro positivo coincide con la regla, incluidos una fecha ausente, una inconsistente, exactamente 8 horas, el estado `RESOLVED` sin regla, `MEDIUM` y un abierto de 1 hora. **Ningún caso indeterminado da TRUE.** La negación cuenta como «cumple» los casos indeterminados 7 y 8. Un contraejemplo con duración absoluta cuenta como incumplido un cierre anterior a la creación. |
| Contrato | `verified_facts` llega al revisor de operación; las pautas están en el prompt y en el mensaje `developer`; los hechos nunca lanzan excepciones (SQL vacío, sin cerrar, recursivo o incompleto). |

**Rechazos anteriores:** se mantienen; no se ha cambiado ninguna expectativa.

## Resultados

| Estado | Resultado |
|---|---|
| Anterior (reconstruido, copia con backend, scripts, suites y frontend) | 986 de 986 (`estado_anterior.txt`) |
| Revisión 11 | **1002 de 1002**, en la cadena y en todas las clases; sin nombres de `TestCase` repetidos (`regresion.txt`) |

`REVISION_11.diff`: validador (contrato y pautas), módulo de hechos y suite.

## Diferencia entre las pruebas y el sistema real

- **Las pruebas usan revisores simulados.** Demuestran que los hechos se
  calculan bien, que llegan al revisor y que el backend no anula su rechazo.
- **No demuestran que el LLM real cambie su juicio.** El revisor real puede
  seguir devolviendo `preserved=false`, rechazar un orden de presentación o
  los aspectos de fechas, y la consulta volvería a fallar. Solo una ejecución
  real puede mostrarlo.

## Límites

- **El linaje cubre poco:** solo proyecciones directas en un nivel de CTE
  sobre una tabla. Subconsultas, varios niveles, `UNION` o claves calculadas
  quedan como `unknown`, y el juicio vuelve al revisor.
- **Cardinalidad:** solo se acredita una igualdad única que coincida con una FK
  del esquema. Una unicidad garantizada por otros medios (por ejemplo, un
  índice único sin FK) no se reconoce.
- **El contexto de filtro es léxico y conservador:** se clasifican como `other`
  formas equivalentes (`expr = TRUE`, paréntesis complejos) y también un alias
  que coincide con otro identificador.
- **P4 sigue pendiente:** la barrera acepta `ELSE FALSE` aunque el valor se
  proyecte y se niegue después. Ahora `filter_contexts` informa de ese uso al
  revisor, pero la barrera no lo rechaza.
- **Límites anteriores vigentes:** el modo formalmente coherente pero
  semánticamente incorrecto de la revisión previa, la copia de `code` y 0
  casos sin agente.
