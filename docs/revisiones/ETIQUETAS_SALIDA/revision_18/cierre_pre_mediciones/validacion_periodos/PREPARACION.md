# Validación real de los periodos relativos (`referencia_r11`): casos para autorizar (NO EJECUTADA)

Fecha: 2026-11-08. Sin arnés congelado todavía: se preparará y probará sin llamadas una vez aprobados estos casos.

## Casos

Una ejecución por caso, por `POST /api/query`, en conversaciones nuevas salvo los seguimientos.

| # | Pregunta | Periodo esperado | Resultado esperado |
|---|---|---|---|
| P1 | `¿Cuántos casos de Cobalto se crearon hoy?` | `current_day` | 0 |
| P2 | `¿Cuántas facturas de Atlas se crearon ayer?` | `previous_day` | 0, con aviso de columna sin zona documentada |
| P3 | `¿Cuántos casos de Cobalto se crearon esta semana?` | `current_week` | 0 |
| P3b | Seguimiento de P3: `¿Y de prioridad HIGH?` | Se conserva `current_week` | 0 |
| P4 | `¿Cuántas facturas de Atlas se crearon en los últimos siete días?` | `last_seven_days` | 0 |
| P5 | `¿Cuántos casos de Cobalto se crearon antes de hoy?` | `before_current_day` | 40 |
| P6 | Seguimiento de P5: `¿Y de prioridad HIGH?` | Se conserva `before_current_day` | 10 |
| P7 | `Muéstrame 3 facturas de Atlas creadas antes de hoy, con su número y su estado.` | `before_current_day` | 3 filas de la referencia de 30 |
| P8 (control) | `¿Cuántos casos de Cobalto están abiertos hoy?` | Ninguno: estado actual, sin filtrar por fecha | 16 (estado OPEN) |

## Criterios (fijados antes de ejecutar)

- **Comunes:** HTTP 200 y `success`, sin pasos fallidos; `sql_query` en el dominio esperado; sin llamadas documentales; perfil `validated`; reglas sin cambios; código = `referencia_r11`.
- **P1-P7:** SQL con el predicado exacto del periodo, compilado por el backend, y recuento igual a una consulta independiente. `transaction_relative_bounds` con los límites esperados del día de la transacción, y la respuesta los muestra con «UTC», «incluido» y «excluido». `day_verified = true`.
- **P2, P4 y P7:** aviso de `public.invoices.created_at` sin zona documentada, si el SQL usa esa columna.
- **P3b y P6:** el periodo se conserva, con límites recalculados de la nueva transacción, y el filtro HIGH se añade.
- **P8:** el SQL no filtra por fecha. Un filtro de fecha es un fallo.

Una aclaración pertinente en un seguimiento recibe una respuesta fijada y se registra por separado, como en C5b. El primer caso que no pase detiene los demás, sin repetir.

## Límites propuestos

| | |
|---|---|
| Peticiones | 9, más hasta 2 respuestas a aclaraciones: **máximo 11** |
| Intentos | **Máximo 110**, con los reintentos del SDK |
| Tope efectivo | **2,50 USD**, con reserva del peor caso de cada intento |
| Esperado | **0,55-0,75 USD** y ≈ 4-5 min |
| Escrituras | Hasta 11 filas en `conversation_turns` |

**Por qué no se repiten E3b, C5 ni E6:** las solicitudes sin periodo no cambian, según las pruebas de `FormatoSolicitudesTests`, y E6 no usa la vía estructurada de periodos.

## Límite conocido

Los datos son de septiembre de 2026: P1 a P4 y P3b dan 0 y no distinguen un día de diferencia. La exactitud de las fronteras la acredita `../zona/comprobar_periodos.py` con filas generadas alrededor del día UTC.
