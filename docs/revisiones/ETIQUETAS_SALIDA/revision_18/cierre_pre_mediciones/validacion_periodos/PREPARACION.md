# Validación real de los periodos relativos (`referencia_r11`): preparación congelada (NO EJECUTADA, sin autorizar)

Fecha: 2026-11-08. Arnés: `validacion_periodos.py`. Pruebas: `prueba_validacion_periodos_offline.py`. Congelación: `congelado/indice.json`.

## Casos

Una ejecución por caso, por `POST /api/query`, en conversaciones nuevas salvo los seguimientos. Todos los recuentos son de filas sobre la entidad indicada.

| # | Pregunta | Resultado esperado | Periodo | Columna | Intervalo aplicado (`D` = día UTC de la transacción) | Filtros a conservar |
|---|---|---|---|---|---|---|
| P1 | `¿Cuántos casos de Cobalto se crearon hoy?` | 0 | `current_day` | `created_at` | `[D, D+1)` | — |
| P2 | `¿Cuántas facturas de Atlas se crearon ayer?` | 0 | `previous_day` | `created_at` | `[D-1, D)` | — |
| P3 | `¿Cuántos casos de Cobalto se crearon esta semana?` | 0 | `current_week` | `created_at` | `[lunes, lunes+7)` | — |
| P3b | Seguimiento de P3: `¿Y de prioridad HIGH?` | 0 | `current_week`, conservado | `created_at` | Recalculado | Periodo y `priority = HIGH` |
| P4 | `¿Cuántas facturas de Atlas se crearon en los últimos siete días?` | 0 | `last_seven_days` | `created_at` | `[D-6, D+1)` | — |
| P5 | `¿Cuántos casos de Cobalto se crearon antes de hoy?` | 40 | `before_current_day` | `created_at` | `(-∞, D)` | — |
| P6 | Seguimiento de P5: `¿Y de prioridad HIGH?` | 10 | `before_current_day`, conservado | `created_at` | Recalculado | Periodo y `priority = HIGH` |
| P7 | `Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado.` | 3 filas de la referencia | `before_current_day` | `created_at` | `(-∞, D)` | Solo `invoice_number` y `status`; `LIMIT 3` |
| P8 (control) | `¿Cuántos casos de Cobalto están abiertos hoy?` | 16 | Ninguno | Ninguna | Sin intervalo | `status = OPEN`, sin filtro de fecha |

## Criterios de aprobación

**Un recuento de 0 no basta.** Cada caso con periodo exige:

| Criterio | Comprueba |
|---|---|
| `sql_forma_exacta` | El SQL compilado es exactamente el esperado: tabla, proyección, condiciones y `LIMIT`, sin condiciones de más |
| `periodo_tipado_en_la_seleccion` | El periodo y la columna están en el contrato de selección, no solo en el SQL |
| `limites_aplicados_correctos` | Los límites leídos en la transacción coinciden con un cálculo independiente desde el instante de esa transacción |
| `dia_utc_comprobado` | Día UTC de la transacción comprobado |
| `limites_visibles_en_la_respuesta` | La respuesta muestra el intervalo con «UTC», «incluido» y «excluido» |
| `aviso_de_columna_coherente` | P2, P4 y P7 avisan de `public.invoices.created_at`; los demás no avisan de nada |
| `no_presenta_como_utc` | No afirma que los datos estén en UTC |
| `resultado_igual_referencia`, `respuesta_contiene_el_valor` | Igual a una consulta independiente; el valor figura en el cuerpo de la respuesta, no dentro de una fecha |
| `filtros_conservados` | Los filtros de la tabla están en el SQL |
| Generales | HTTP 200, `success`, sin pasos fallidos, `sql_query` en el dominio correcto, sin llamadas documentales, respuesta publicada |

**Seguimientos:** además, historial persistido y `limites_de_una_nueva_transaccion` (instante posterior al del turno anterior).

**Control P8:** `sin_filtro_temporal`; el SQL no usa fechas ni instante actual.

**Comunes a todos:** perfil `validated`, sin `missing_not_excluded` en las solicitudes, reglas sin cambios y sin contradicción en la respuesta publicada.

**Aclaraciones en un seguimiento:** se registran aparte. Si es pertinente, recibe la respuesta fijada (`Contar los casos creados esta semana con prioridad HIGH` o `Contar los casos creados antes de hoy con prioridad HIGH`) con su `clarification_id`, y se exigen los mismos criterios. Si no es pertinente, no se responde y no pasa.

**Antes de gastar:** el arnés ejecuta las comprobaciones de solo lectura `comprobar_dia_utc.py`, `comprobar_antes_de_hoy.py` y `comprobar_periodos.py`, esta última con filas generadas alrededor del día UTC. Si alguna falla, no arranca.

**El primer caso que no pase detiene los demás,** sin repetir.

## Límites conjuntos

| | |
|---|---|
| Peticiones | **Máximo 11:** 9 más hasta 2 respuestas a aclaraciones |
| Intentos a OpenAI | **Máximo 110**, contando los reintentos del SDK |
| Tope efectivo | **2,50 USD** |
| Esperado | **0,55-0,75 USD**, ≈ 4-5 min |
| Escrituras | Hasta 11 filas en `conversation_turns` |

El registrador comprueba cada intento antes de enviarlo con su peor caso: Sol ≈ 1,43-1,54 USD, sin tope de salida. Con 2,50 USD, un intento de Sol cabe mientras lo gastado no supere ≈ 0,96 USD. Si no cabe, no se envía y la ejecución se detiene.

## Límites de esta validación

- **P1-P4 y P3b dan 0:** con datos de septiembre de 2026 no distinguen un día de diferencia. Por eso se exigen el SQL, los límites aplicados y su presentación, y la frontera la acreditan las filas generadas.
- **Una ejecución por caso:** es una señal, no una tasa.
- **E3b, C5 y E6 no se repiten,** porque las solicitudes sin periodo no cambian.

## Comando (solo tras autorización expresa)

Desde `prototype/`, con PostgreSQL activo y el puerto 8001 libre:

```powershell
..\.venv\Scripts\python.exe -X utf8 docs/revisiones/ETIQUETAS_SALIDA/revision_18/e4/ejecucion/lanzar.py .env docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos/validacion_periodos.py ejecutar --autorizado docs/revisiones/ETIQUETAS_SALIDA/revision_18/cierre_pre_mediciones/validacion_periodos/salida
```
