# E5/R1, comprobación C (D16): conteo agregado con datos reales

Estado: **validado en una ejecución real** (2026-10-29).

## Ejecución

- **Quién:** el usuario, una vez, desde el frontend, en una conversación
  nueva.
- **Pregunta:** la de `COMPROBACIONES.md`, sección C ("¿Cuántas facturas de
  Atlas están en estado rechazado?").
- **Evidencia:** informe del usuario. El log y la respuesta JSON no están
  guardados en el repositorio.

## Referencia independiente

- **Consulta:** `SELECT COUNT(*) FROM public.invoices WHERE status = 'REJECTED';`.
- **Cómo:** ejecutada por el usuario en PostgreSQL, en una transacción
  `READ ONLY`, fuera del backend.
- **Resultado:** 12.

## Criterios (`COMPROBACIONES.md`, sección C)

| Criterio | Observado | Resultado |
|---|---|---|
| `generated_sql` filtra por `status = 'REJECTED'` y agrega con `COUNT` | `COUNT(*)` con `status = 'REJECTED'`, sin `LIMIT` | Cumple |
| `[SQL DIAGNOSTICO].rows`: una fila con el valor calculado | `count = 12` | Cumple |
| `[RESULT SIZE]`: `returned_count=1`, `total_count=1`, `measures=result_rows` | Describe una fila del resultado | Cumple |
| El número de la respuesta es el de la fila, no `returned_count` | La respuesta usa 12 | Cumple |
| Coincide con la referencia | 12 = 12 | Cumple |
| Sin bloque de límite | Sin `LIMIT` ni truncado | Cumple |
| Sin reparación SQL ni corrección de síntesis | Ninguna | Cumple |

**Coherencia con otras ejecuciones (no es una prueba):** 18 facturas no
rechazadas (secuencia del 2026-10-29) más 12 rechazadas suman las 30 del
conteo sin filtro del 2026-10-28. Es compatible con que ninguna factura tenga
`status` nulo, pero se midió en ejecuciones y días distintos.

## Qué no acredita

- **Una sola ejecución:** el redactado depende del modelo.
- **Pruebas en real de E5/R1:** solo SQL. La comprobación A (Monday, más
  coincidencias que `top_k`) sigue pendiente.
