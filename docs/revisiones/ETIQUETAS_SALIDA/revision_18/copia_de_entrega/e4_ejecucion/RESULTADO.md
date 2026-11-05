# E4: regresión funcional real (2026-11-03): resultado y diagnóstico

**Autorización:** congelación en solo lectura y, si pasaban las verificaciones previas, una única ejecución conforme
a `../PREPARACION.md`. Límites: ≤ 15 llamadas por turno, ≤ 60 en total y ≤ 1,50 USD; mismos modelos, aislamiento y
paradas. C5b solo si C5a pasaba, en la misma conversación. Sin correcciones ni repeticiones automáticas.

**Congelación** (`../congelado/`, `congelacion.txt`): lecturas de PostgreSQL y de Monday, sin escrituras. Todas
las referencias coinciden con las de las ejecuciones reales anteriores:
- facturas REJECTED: 12;
- intentos de movimiento de Boreal: 101;
- facturas no rechazadas: 18;
- tareas de Boreal con prioridad Alta: `13197483532`, `13197484812` y `13197485158`;
- página 589825 v2 indexada como general (1 fragmento, `domain NULL`).

**Verificaciones previas a las llamadas:** todas pasaron (código igual al congelado, 36 páginas en su versión,
referencias iguales).

**Evidencia** (`salida/<turno>/`): entradas y respuestas completas sin claves (revisado), `log.txt`,
`respuesta.json`, y `resumen.json` en `salida/`. La consola está en `consola.txt`.

**Escrituras:** 6 turnos guardados en el historial **en memoria**; ninguna consulta pendiente. Sin cambios de
código ni de criterios durante la prueba.

## Resultado: 5 de 6 turnos pasan; E4 no pasa

| Turno | Tipo | Resultado | Llamadas | USD |
|---|---|---|---|---|
| C1 SQL atlas | regresión | **pasa** | 7 | 0,0616 |
| C2 SQL boreal | caso nuevo en esta forma | **pasa** | 8 | 0,0482 |
| C3 Monday con filtro | regresión | **pasa** | 3 | 0,0083 |
| C4 RAG general | caso nuevo | **pasa** | 2 | 0,0051 |
| C5a seguimiento, listado | regresión | **pasa** | 8 | 0,0565 |
| C5b seguimiento, total | regresión | **no pasa** | 5 | 0,0102 |

Total: **33 llamadas, 0,1898 USD**. Sin paradas del arnés. Gasto real acumulado: **9,34 USD**.

### Detalle por turno

**C1:**
- SQL estructurado, sin reparación: `SELECT COUNT(*) AS count FROM public.invoices WHERE ("status" = 'REJECTED');`
  → 12, igual a la referencia.
- Respuesta: «**12** facturas de Atlas están en estado rechazado.» Sin corrección de síntesis.

**C2:**
- SQL estructurado: `SELECT COUNT(*) AS count FROM public.movement_attempts;` → 101, igual a la referencia.
- Respuesta: «**101** intentos de movimiento en Boreal.» Sin corrección.

**C3:**
- `monday_search` boreal con filtro por columna (`color_mm7rhxmv`, `label_ids` `["110"]`): 3 coincidencias,
  `truncated=false`.
- Fuentes: `13197484812`, `13197483532` y `13197485158`, **iguales** a la lectura del tablero por texto visible.
- La respuesta enumera las tres tareas. Sin corrección.

**C4:**
- `rag_search` con `domain=null`; fragmento de la página 589825.
- Fuente: «Procedimiento general de soporte».
- Respuesta: Funcional, Técnica, Acceso, Datos. Sin corrección.

**C5a:**
- SQL estructurado: `SELECT "invoice_number", "status" FROM public.invoices WHERE ("status" <> 'REJECTED') LIMIT
  5;` → INV-1001, INV-1002, INV-1004 (PENDING), INV-1006 e INV-1007. Todas son filas de la referencia y ninguna es
  REJECTED. La respuesta contiene cada número y estado.
- **Síntesis:** en el 1.er intento, mini volvió a citar `field: "rows"` (`reference_invalid`) y declaró palabras
  sueltas como valores. La única corrección recibió, **por primera vez en real**, `sql_reference_fields` con
  `available_columns: ["invoice_number", "status"]` (opción 1). El 2.º intento citó `invoice_number` y `status` por
  fila y fue aceptado (`outcome: corrected`). Es una sola ejecución: muestra que la ayuda **puede** bastar, no que
  baste siempre.

**C5b:** ver el diagnóstico.

## Diagnóstico de C5b (sin corregir)

**Recorrido** (`salida/C5b_seguimiento_total/`):
1. **Historial:** se cargó el turno anterior (en memoria).
   - **Revisión del alcance:** `same_selection`, `explicit_reference`.
   - **Planificación:** un paso SQL atlas sobre la misma selección.
2. **Intérprete del estado** (mini, `AnalysisChange`): **correcto**. `mode=follow_up`, `changes=[]`: conserva la
   población y la exclusión `status` («no estén rechazadas»).
3. **Revisor del estado** (mini, `AnalysisStateReview`): **erróneo**. Devolvió `valid=false`: «key=status;
   criterio='Facturas que no estén rechazadas.' … es una preferencia de presentación derivada de la petición
   anterior, no un filtro de pertenencia».
   - La exclusión es un criterio de pertenencia (`kind=membership`).
   - Las preferencias de presentación del turno anterior estaban aparte, en `previous_request_output`
     (`output_limit`, `output_columns`), y el revisor las recibió separadas.
4. **Única corrección:** el intérprete siguió al revisor y propuso `remove` de `status`.
5. **Barrera determinista del backend:** con `same_selection` no se pueden retirar criterios. Rechazó el cambio,
   así que el paso quedó `analysis_preparation_failed`, `status=failed` y sin respuesta. **No se ejecutó un SQL
   incorrecto ni se publicó una cifra equivocada** (sin la exclusión habría contado todas las facturas).

**Clasificación:** **fallo de regresión** (el caso funcionó en real el 2026-10-29), causado por un **error del
modelo revisor del estado** (gpt-5.4-mini): rechazó un estado correcto, y la corrección siguió ese error.

**No lo causa la revisión 18:**
- `analysis_state_service.py` y `conversation_scope_review_service.py` son idénticos a los de `prototype`;
- la diferencia de `orchestrator_service.py` solo clasifica la documentación no disponible;
- los cambios de esta revisión (generación, reparación, síntesis y comprobación documental) no intervienen antes
  del fallo.

**Debilidad de diseño visible:**
- Con `same_selection`, el backend ya sabe de forma determinista que los criterios no pueden cambiar, y aun así
  consulta al revisor LLM sobre su compatibilidad. Un rechazo falso del revisor consume la única corrección y
  termina en un fallo controlado.
- La respuesta es segura (no inventa), pero el seguimiento no se completa.
- Con una ejecución no se puede medir la frecuencia.

**Opciones** (no aplicadas; requieren tu decisión):
1. **Con `same_selection` y `changes=[]`,** el revisor no puede pedir que se retiren o cambien criterios. Su
   objeción a un criterio de pertenencia ya vigente se registra como revisión no concluyente y no consume la
   corrección. La barrera determinista ya garantiza la selección. Es un cambio en `analysis_state_service`, con
   pruebas sobre este recorrido grabado.
2. Hacer configurable el modelo del revisor del estado y comparar sobre la petición grabada, como en la
   comparación de generación. Tiene coste.
3. Repetir solo C5a y C5b para estimar la variabilidad. Tiene coste y no corrige nada.

Mi recomendación es la 1, sin llamadas, y después una ejecución única de C5a+C5b si la autorizas.

## C2 y C4 (casos nuevos)

Ambos pasan. **No** son regresiones en sentido estricto: es la primera validación real de un conteo boreal como
pregunta propia y de una consulta RAG de documentación general. Sirve una sola vez.

## Qué queda validado y qué no

- **Validado una vez,** con estos datos y este código:
  - conteos SQL en atlas y boreal;
  - listado SQL con exclusión;
  - Monday con filtro por columna;
  - RAG general;
  - corrección de síntesis con columnas reales (opción 1).
- **No validado:**
  - el seguimiento conversacional (C5b) con este código;
  - la robustez frente a la variabilidad;
  - la comprobación desde el frontend;
  - la integración.

E3a y E3b no se repitieron. No se integró nada. No se modificaron la base activa, Monday ni Confluence: la
congelación y las referencias fueron solo de lectura, y el historial quedó en memoria.
