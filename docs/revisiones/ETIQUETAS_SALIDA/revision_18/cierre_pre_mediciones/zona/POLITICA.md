# Política temporal de las consultas SQL

Fecha: 2026-11-08. Rama `cierre/pre-mediciones`. Implementada; sin validación con LLM.

## Semántica comprobada de las columnas (solo lectura, `columnas_temporales.txt`)

Todas las columnas temporales autorizadas son `timestamp without time zone` (salvo `public.invoices.issue_date`, `date`). No guardan zona, los datos
simulados son fechas escritas a mano en septiembre de 2026 y ni la tabla ni el registro indican su zona.

| Dominio | Columnas | Zona documentada |
|---|---|---|
| **Cobalto** | `support.cases.created_at`, `closed_at` | **UTC**, en «Cobalto - Gestión de SLA» v6 (decisión D7b, `revision_12/propuesta_documentacion_sla/`) |
| Cobalto | `support.cases.updated_at`, `case_events.event_at`, `case_reopenings.reopened_at`, `resolved_at` | No documentada |
| Atlas | `invoices.created_at`, `updated_at`, `processing_attempts.attempted_at`, `manual_reviews.requested_at`, `resolved_at` | No documentada |
| Boreal | `inventory.updated_at`, `movements.created_at`, `updated_at`, `movement_attempts.attempted_at` | No documentada |

Es la única mención de zona en la documentación indexada. **No se extiende a otras columnas:** `TEMPORAL_COLUMN_ZONES` solo contiene esas dos.

## Política

1. **Sesión.** El ejecutor fija `SET LOCAL TIME ZONE 'UTC'` en cada transacción, antes de la consulta. El instante actual no depende de la
   configuración del servidor ni del cliente.
2. **Instante mostrado.** Si la consulta usa una función de instante actual, se obtiene `CURRENT_TIMESTAMP` en **su misma transacción**, antes de
   ejecutarla. Es el mismo valor que ve la consulta, salvo `statement_timestamp()` y `clock_timestamp()`, que por definición avanzan.
3. **Qué significa «hoy».** El día natural en UTC que contiene el instante de la transacción, de 00:00 a 24:00 UTC. Lo traduce a SQL el modelo. El backend **sí comprueba** el
   valor en las formas soportadas: `CURRENT_DATE` y el instante actual reducido a fecha con `::date`, `CAST(... AS date)`, `date(...)` o `date_trunc('day', ...)`, con o sin `AT TIME ZONE 'UTC'`. Lee
   `CURRENT_DATE` en la misma transacción y lo compara con el día UTC de su instante. Solo si coinciden, la respuesta muestra «Día actual usado en la consulta». Otra forma de escribirlo no se
   reconoce y no se afirma ningún día. Una expresión en otra zona se declara como tal. El backend no comprueba que el usuario quisiera ese día ni que «ayer» o «este mes» estén bien calculados.
4. **Zona pedida explícitamente.** Si el usuario nombra una zona, el SQL puede aplicarla con `AT TIME ZONE`. El backend la **muestra** en «Zona aplicada
   en la consulta», pero no verifica que sea la pedida. Una zona no pedida también se mostraría.
5. **Columnas sin zona documentada.** No se les asigna ninguna zona. La respuesta las avisa en «Sin zona documentada» y explica la comparación ejecutada (tabla siguiente). Si el dato corresponde a otra
   zona, el resultado puede desplazarse tanto como la diferencia entre esa zona y UTC.
6. **Sin instante actual.** Una consulta con fechas absolutas compara los valores tal como están almacenados y no recibe aviso.
7. **Periodos relativos en la vía estructurada.** Representa hoy `[D, D+1)`, ayer `[D-1, D)`, antes de hoy `(-∞, D)`, esta semana de lunes a lunes y últimos siete días `[D-6, D+1)`, con `D` el día UTC de la transacción. Los límites se leen en esa transacción con las mismas expresiones de la consulta y se muestran con su zona. En un seguimiento se conserva el periodo y se recalculan. Otras expresiones y las agrupaciones temporales no se representan en esta vía.

## Comparación que se ejecuta realmente

Comprobado en PostgreSQL con la conexión iniciada en `Pacific/Kiritimati` (`zona/comprobar_dia_utc.txt`).

| SQL | Qué hace PostgreSQL con la sesión en UTC | Limitación |
|---|---|---|
| `columna < CURRENT_TIMESTAMP` o `now()` | Convierte el valor sin zona a `timestamptz` **con la zona de la sesión**, y compara instantes | Trata de hecho el dato como UTC. Si estaba en otra zona, el resultado se desplaza |
| `columna < LOCALTIMESTAMP` | Compara dos valores sin zona; `LOCALTIMESTAMP` es la hora UTC de la sesión | Igual |
| `columna::date = CURRENT_DATE` | Compara fechas; `CURRENT_DATE` es el día UTC | El día del dato es el almacenado: un valor local cercano a medianoche puede caer en otro día UTC |
| `columna AT TIME ZONE 'X'` | Interpreta el valor en la zona X, escrita en el SQL | La zona la eligió el modelo; se muestra, no se verifica |

Solo en `support.cases.created_at` y `closed_at` la conversión a UTC coincide con la documentación.

## Dónde se ve

Bloque «Criterios aplicados» de la respuesta, redactado solo por el backend. No se envía al modelo de síntesis.

## Comprobado (`comprobacion_real_solo_lectura.txt`, sin LLM)

Día actual (`comprobar_dia_utc.py`): las 8 formas soportadas dan el día UTC de la transacción con la conexión en `Pacific/Kiritimati`, `Etc/GMT+12` y `America/Lima`; sin el ejecutor, `CURRENT_DATE` en Kiritimati daba otro día. Una expresión en otra zona se clasifica como tal.

Con una conexión iniciada en `America/Lima`: sin el ejecutor, `TIMESTAMP '…12:00' = TIMESTAMPTZ '…12:00+00'` da `false`; con el ejecutor, `true`. La
sesión queda en UTC y el instante capturado coincide al microsegundo con el que devuelve la propia consulta.

## No comprobado

- **Con LLM:** E6 y los demás casos no se han repetido. El hecho del revisor pasa a indicar sesión fijada, lo que cambia su entrada.
- **Interpretación de «hoy» por el modelo:** se prueba en la revalidación con T1 y T2 (`../PLAN_REVALIDACION.md`).

## Decisión

Las columnas sin zona documentada conservan el aviso y no reciben una zona por defecto (decisión del usuario, 2026-11-08).
