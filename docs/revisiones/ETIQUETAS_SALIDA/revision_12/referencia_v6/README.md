# Referencia independiente del SLA según la documentación v6

Fecha: 2026-10-29.

- Sin llamadas al LLM ni cambios de producción.
- Solo lectura sobre la base activa (sesión `READ ONLY` con `rollback`).

**Herramienta:** `referencia_sla_v6_lectura.py`. Aplica a mano el texto
publicado en la versión 6 de «Cobalto - Gestión de SLA»
(`../publicacion_sla/`):

- **Instante de referencia:** `transaction_timestamp()`, es decir, el inicio
  de la transacción de lectura. Es único y constante.
- **Zona:** `created_at` y `closed_at` se interpretan en UTC con
  `AT TIME ZONE 'UTC'`, sea cual sea la zona de la sesión.
- **Abiertos:** `closed_at` no interviene. Una creación posterior al instante
  es una duración negativa: indeterminado.
- **Cerrados:** son indeterminados si falta una fecha, si la duración es
  negativa, o si el cierre o la creación son posteriores al instante.
- **RESOLVED, otros estados y estado nulo:** indeterminados.
- **Duración:** exacta, en microsegundos, con umbral estricto (> 8 h para
  HIGH).
- **Indeterminados:** fuera de ambos recuentos. `updated_at` no se lee.

**Referencia anterior (evidencia histórica, sin cambios):**
`../../revision_8/herramientas/referencia_sla_lectura.py`. Aplicaba la versión 5
de la documentación.

## 1. Comprobación con la matriz aprobada (`matriz.json`)

**Cómo se comprueba:**

- la clasificación es **la misma consulta SQL** que se aplica a los datos, pero
  sobre filas `VALUES`, sin tablas ni escrituras;
- `T` = 2026-10-29 12:00 UTC;
- se ejecuta con dos zonas de sesión distintas, `UTC` y `America/Lima`.

| Resultado | Detalle |
|---|---|
| **30 de 30 correctos** | E1–E25 de la matriz aprobada y cinco límites adicionales |
| Independiente de la zona de la sesión | Mismos resultados con `UTC` y `America/Lima` |
| Límites de precisión | E2 (8 h exactas): cumplido. E3, E25 y L1 (8 h + 1 µs): incumplidos. E4 (8 h 40 min, sin redondear): incumplido. E24 (04:00 almacenado → 8 h en UTC): cumplido |
| Límites del instante | L2 (creación = `T`): cumplido. L3 (creación = `T` + 1 µs): indeterminado. E6 (cierre = `T`): incumplido. L4 (cierre = `T` + 1 µs): indeterminado. L5 (cerrado en `T` con duración 0): cumplido |
| `closed_at` en abiertos | E10, E11, E12 y L1 se calculan desde la creación, sin que `closed_at` intervenga |

E26 (`updated_at` no interviene) se cumple por construcción: la herramienta no
lee esa columna.

## 2. Aplicación a los datos actuales (`datos_actuales.json`)

Instante de referencia: `2026-10-29 21:33:55.516333+00`. Sesión `Etc/UTC`,
solo lectura.

| Clave del agente | Etiqueta | Incumplidos | Cumplidos | Indeterminados |
|---|---|---|---|---|
| 2 | Luis Mendoza | 4 | 0 | 0 |
| 4 | Diego Salazar | 3 | 0 | 0 |
| 6 | José Castro | 3 | 0 | 0 |
| **Total** | | **10** | **0** | **0** |

**Otros datos:**

- **Por estado:** 2 CLOSED, 4 IN_PROGRESS y 4 OPEN, todos incumplidos. Ningún
  caso HIGH está en un estado sin regla.
- **Casos de las reglas nuevas:** 0 casos HIGH sin agente, 0 abiertos con
  `closed_at` y 0 indeterminados (ninguna fecha ausente, negativa ni futura).
- **Sensibilidad al instante:** 0 casos abiertos en ±120 min del umbral.

**Comparación con la referencia anterior** (`comparacion_referencia_v5.json`,
ejecutada 12 s después):

- mismo total (10) y mismo desglose por agente (2: 4, 4: 3, 6: 3);
- 0 casos sin agente y 0 cierres anteriores a la creación.

**Con los datos actuales, las reglas nuevas no cambian el resultado.**

## 3. Qué podrá validar la consulta real

**Lo que sí podrá contrastar:**

- **El resultado esperado con los datos actuales:** 10 casos HIGH incumplidos,
  con 4, 3 y 3 por las claves de agente 2, 4 y 6. **No habrá fila «Sin
  asignar»**, porque no hay casos HIGH sin agente.
- **El recorrido documental con el texto v6:** recuperación, citas del
  revisor, `inconsistent_data` frente a la lista cerrada, el orden por
  política (Q3) y las pruebas de Q2 y Q4.
- **Que el resultado no dependa del momento.** Con 0 casos frontera en ±120
  min, el recuento es comparable si la consulta se ejecuta dentro de esa
  ventana. Si no, conviene volver a ejecutar esta referencia (solo lectura)
  justo después.

**Lo que no podrá demostrar con estos datos:**

- que el SQL generado trate correctamente las fechas futuras, las duraciones
  negativas, los estados sin regla o `closed_at` en abiertos, porque no hay
  ningún caso así;
- la etiqueta «Sin asignar»;
- que el SQL use UTC explícito o dependa de la sesión, porque coinciden.

**Sin cambios de producción.** Comprobar esas reglas con casos reales exigiría
crear datos y no se ha hecho.

**Comparación tras la consulta real:**

- con `[SQL CANDIDATE]` o el SQL final, el JSON y esta referencia ejecutada
  justo después;
- no basta `status=success` si hay `partial_tool_failure`;
- tampoco basta un total igual si los grupos o las etiquetas difieren.
