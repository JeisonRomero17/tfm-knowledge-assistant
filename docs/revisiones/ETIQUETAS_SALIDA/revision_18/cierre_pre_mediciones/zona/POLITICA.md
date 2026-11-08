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
3. **Qué significa «hoy».** El día natural en UTC que contiene el instante de la transacción, de 00:00 a 24:00 UTC. Las expresiones relativas («ayer»,
   «este mes», «últimos 7 días») se calculan desde ese instante. Lo traduce a SQL el modelo: el backend no comprueba esa traducción.
4. **Zona pedida explícitamente.** Si el usuario nombra una zona, el SQL puede aplicarla con `AT TIME ZONE`. El backend la **muestra** en «Zona aplicada
   en la consulta», pero no verifica que sea la pedida. Una zona no pedida también se mostraría.
5. **Columnas sin zona documentada.** PostgreSQL las compara con el instante actual usando la zona de la sesión. Esto es una mecánica, **no** una
   afirmación sobre el dato: la respuesta lo avisa en «Sin zona documentada» y dice que el resultado depende de esa suposición.
6. **Sin instante actual.** Una consulta con fechas absolutas compara los valores tal como están almacenados y no recibe aviso.

## Dónde se ve

Bloque «Criterios aplicados» de la respuesta, redactado solo por el backend. No se envía al modelo de síntesis.

## Comprobado (`comprobacion_real_solo_lectura.txt`, sin LLM)

Con una conexión iniciada en `America/Lima`: sin el ejecutor, `TIMESTAMP '…12:00' = TIMESTAMPTZ '…12:00+00'` da `false`; con el ejecutor, `true`. La
sesión queda en UTC y el instante capturado coincide al microsegundo con el que devuelve la propia consulta.

## No comprobado

- **Con LLM:** E6 y los demás casos no se han repetido. El hecho del revisor pasa a indicar sesión fijada, lo que cambia su entrada.
- **Interpretación de «hoy» por el modelo.**

## Decisión pendiente

Si las columnas sin zona documentada deben declararse (documentación o registro) o seguir avisándose como hasta ahora.
