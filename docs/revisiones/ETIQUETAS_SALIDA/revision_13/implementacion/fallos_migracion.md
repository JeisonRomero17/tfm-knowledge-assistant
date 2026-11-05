# Revisión 13 · clasificación de los fallos de la regresión durante la migración

Fecha: 2026-10-29. Se registra **antes** de adaptar más fixtures, como pidió el
responsable.

## Recuento

| Momento | Resultado |
|---|---|
| Justo después de cambiar el código (P1–P5) y antes de tocar fixtures | 90 fallos (66 fallos y 24 errores, con subtests) |
| Tras traducir las citas de `op_review` con el helper | **52** (48 fallos y 4 errores, con subtests) en 30 métodos de prueba |
| Tras quitar del helper la clasificación automática de «no condición» y traducir las citas en `cobertura_formulas`, `retiro_ausente_y_prueba_documental` y `contradicciones_operacion` | **18** (15 fallos y 3 errores) |

## Clasificación de los 30 métodos (los 52 fallos)

Ningún fallo revela, hasta ahora, un defecto del código de producción. Todos
corresponden a uno de los tres cambios intencionales de contrato:

- **C-P2:** `document_quotes` deja de existir en la revisión de operación. Un
  fixture que lo usa produce `document_refs` ausente: un error de validación
  de pydantic o «sin evidencia verificable».
- **C-P1:** una revisión verified sin `conditions`, o con unidades sin
  clasificar en un fragmento citado, se rechaza: «verificado sin condiciones
  desglosadas» o «Cobertura del texto documental incompleta».
- **C-P4a:** si la barrera rechaza el primer candidato, la llamada disponible
  es la revisión de operación, no la de criterios. Los simuladores que
  esperaban otro orden de llamadas reciben otra respuesta (`pop from empty
  list`, otro tipo de revisión o mensajes desplazados).

| Suite | Métodos | Causa | Estado |
|---|---|---|---|
| `verificar_aplicabilidad_documental` | 4 | C-P2 (`op_review`) | Resueltos al traducir las citas (sin cambiar expectativas) |
| `verificar_cobertura_formulas` | 6 | C-P2 (`op_review`); 2 cambian `document_quotes` directamente | 4 resueltos por `op_review`. Los 2 restantes se tradujeron: cita vacía → referencias vacías; paráfrasis → referencia rechazada. Mismo mensaje esperado («sin evidencia verificable») |
| `verificar_retiro_ausente_y_prueba_documental` | 7 | C-P2; C-P1 (condiciones con líneas de otro candidato) | 5 por `op_review`. La cita inventada se traduce a una referencia rechazada (mismo mensaje «evidencia literal»). La prueba con otro SQL actualiza también las `sql_lines` de las condiciones |
| `verificar_revision_documental_coherente`, `verificar_sin_criterios_documentales`, `verificar_reparacion_reglas_condicionales`, `verificar_esquema_revision_completa`, `verificar_ramas_estructurales` | 13 | C-P2 (`op_review`) | Resueltos por `op_review` |
| `verificar_contradicciones_operacion` | 10 | C-P2 en `reply()`; después C-P1 (cobertura del fragmento SLA) | 8 resueltos por la traducción. **2 pendientes** de clasificación explícita de unidades (ver abajo) |
| `verificar_hechos_operacion` | 1 | C-P2 (revisión registrada de la revisión 10, con `document_quotes`) | Pendiente |
| `verificar_etiquetas_salida`, `verificar_ausencia_relacion` (4), `verificar_presentacion_reparacion` (2), `verificar_reparacion_explicita`, `verificar_reparacion_etiqueta_sla` | 9 | C-P2 en el simulador de la revisión de operación. En las de reparación, además C-P4a | Pendientes |
| `verificar_evidencia_revisor_sla` | 6 | C-P4a (orden y tipo de llamadas tras el rechazo de la barrera) y C-P2 | Pendientes |

## 18 fallos actuales

| Suite · prueba | Síntoma | Causa |
|---|---|---|
| `contradicciones_operacion` · `test_identity_and_missing_data…`, `test_other_left_conjunct…` | «Cobertura del texto documental incompleta… «El SLA mide…»» | C-P1. El fixture cita solo algunas unidades del fragmento. Ya no se marcan automáticamente como no condición, así que hay que clasificarlas explícitamente en el fixture |
| `ausencia_relacion` (4), `etiquetas_salida`, `presentacion_reparacion` (2), `reparacion_explicita`, `hechos_operacion` | pydantic: `document_refs` ausente | C-P2: simuladores con `document_quotes` |
| `evidencia_revisor_sla` (6) | `pop from empty list`; listas de llamadas o de candidatos distintas; «Evidencia del revisor…» en la reparación | C-P4a (orden de llamadas) y C-P2. Hay que comprobar en cada prueba que el mensaje cambia solo por el orden, y no por un defecto |

**Regla de la migración:**

- no se cambia ninguna expectativa de rechazo;
- si una prueba que esperaba un rechazo pasara a aceptarse, o al revés, sin
  explicarlo uno de estos tres cambios, se registraría como defecto del código.

## Estado final

- Tras adaptar los simuladores (C-P2), clasificar explícitamente las unidades (C-P1) y ajustar el orden de llamadas (C-P4a): **0 fallos**; 1049 de 1049 antes de la suite nueva y 1064 de 1064 con ella.
- **Ningún fallo reveló un defecto del código de producción.**
- **Dos fallos introducidos durante la migración**, ambos en fixtures y ya corregidos:
  - orden de traducción en `coherent_reviews`;
  - condición de `default_behavior` ausente en `sla_conditions`.
- **Una expectativa propia de la suite nueva** se corrigió porque la cuenta correcta es 2: la unidad omitida está en dos fragmentos solapados.
