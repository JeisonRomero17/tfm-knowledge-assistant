# E4: regresión funcional real — preparada para autorizar (no ejecutada)

Fecha: 2026-11-03. Arnés: `comprobar_e4.py`. Pruebas sin red: `prueba_e4_offline.py`, 11/11. Reutiliza
`comprobar_e3.py` sin modificarlo. El código de producción no cambia; es el de `congelado_r2`, con el que E3b se
aprobó.

## Alcance

Las 5 consultas previstas en `PLAN.md` §E4, que ya funcionaban en ejecuciones reales anteriores. Se ejecutan una
vez cada una, por `OrchestratorService.ask`, en este orden: C1, C2, C3, C4, C5a, C5b. Cada caso usa su propia
conversación; C5a y C5b comparten una.

**Qué no incluye:**
- E3a y E3b, ya validadas, que no se repiten;
- la comprobación desde el frontend (posterior, `PLAN.md`);
- la integración;
- escrituras en la base activa o en Confluence.

**Modelos:** los mismos que validaron E3 (`comprobar_e3.ENV`).
- gpt-6.1-sol medium en la generación y la reparación SQL. Las etapas documentales también quedan en Sol, aunque
  ningún caso debería usarlas.
- gpt-5.4-mini en el resto.

Es la configuración que se quiere validar. Las ejecuciones reales anteriores de estos casos usaban mini también en
la generación: aquí se comprueba que siguen funcionando con la configuración actual.

**Aislamiento:**
- **Historial:** la conexión del servicio de historial se sustituye por una base en memoria. El código de
  producción construye, guarda y vuelve a leer cada turno, con su mismo SQL, pero no se escribe en
  `assistant_config.conversation_turns`.
- **Consulta pendiente de Monday:** se captura en memoria.
- **Almacén documental:** en memoria.
- **PostgreSQL, Confluence y Monday:** solo lectura.

## Casos

Los valores esperados proceden de las ejecuciones reales citadas. La congelación los vuelve a leer en solo
lectura y la ejecución se detiene si difieren.

**Criterios comunes**, que se aplican a todos los casos y son obligatorios:
- sin error;
- `status=success`;
- ningún paso fallido;
- todos los pasos usan la herramienta y el dominio esperados;
- ninguna llamada documental (`RuleExtraction` o `DocumentaryRuleReview`);
- ninguna consulta pendiente;
- respuesta publicada sin error de síntesis.

**Aprobación de E4:** los 6 turnos pasan todos sus criterios.

### C1. SQL atlas: conteo filtrado

- **Pregunta:** «¿Cuántas facturas de Atlas están en estado rechazado?»
- **Origen:** `E5_R1/comprobacion_C_2026-10-29.md` (D16), validado en real.
- **Resultado esperado:** 12.
- **Evidencia que se verificará:** el paso SQL `atlas`; sus filas, comparadas con
  `SELECT COUNT(*) FROM public.invoices WHERE status = 'REJECTED'`, ejecutada en solo lectura; la respuesta.
- **Criterio de aprobación:** comunes; una fila con el valor de la referencia; la respuesta contiene ese valor.

### C2. SQL boreal: conteo

- **Pregunta:** «¿Cuántos intentos de movimiento hay en Boreal?»
- **Origen:** `EJECUCION_REAL_2026-10-28`, ronda 2, caso 4 (101). Allí era un seguimiento; aquí es una pregunta
  propia. **No hay** un caso boreal independiente validado antes.
- **Resultado esperado:** 101.
- **Evidencia que se verificará:** el paso SQL `boreal`; sus filas, comparadas con
  `SELECT COUNT(*) FROM public.movement_attempts`; la respuesta.
- **Criterio de aprobación:** comunes; una fila con el valor de la referencia; la respuesta lo contiene.

### C3. Monday con filtro

- **Pregunta:** «¿Qué tareas del proyecto Boreal tienen prioridad Alta?»
- **Origen:** `LISTADO_MONDAY/ronda_real_2026-10-28` (D19), validado en real.
- **Resultado esperado:** 3 tareas: `13197483532`, `13197484812`, `13197485158`.
- **Evidencia que se verificará:**
  - el paso `monday_search` `boreal`;
  - que el filtro se ejecutó por columna (`search_by_column_filters`: `filters` como lista resuelta, sin
    `text_search`, `truncated=false`);
  - los `item_id` de las fuentes, frente a la lectura del tablero por el texto visible `Alta` de `Prioridad`
    (como `reference_d19.py`).
- **Criterio de aprobación:** comunes; filtro por columna; las fuentes son exactamente las tareas de la
  referencia; ninguna `confirmation_required`.

### C4. RAG general

- **Pregunta:** «Según el procedimiento general de soporte, ¿en qué categorías se clasifica inicialmente una
  incidencia?»
- **Origen:** caso nuevo. **No hay un caso RAG general validado en real.** El hecho es literal en la página
  589825 v2 («Procedimiento general de soporte»), tabla de clasificación.
- **Resultado esperado:** Funcional, Técnica, Acceso y Datos.
- **Evidencia que se verificará:**
  - el paso `rag_search` con `domain=null`;
  - los fragmentos recuperados (`page_id` 589825);
  - las fuentes Confluence;
  - en la congelación, que los fragmentos de esa página están indexados con `domain NULL`.
- **Criterio de aprobación:** comunes; la página está entre los recuperados y entre las fuentes; la respuesta
  contiene las cuatro categorías.

### C5a. Seguimiento, turno 1: listado

- **Pregunta:** «Muéstrame 5 facturas de Atlas que no estén rechazadas, con su número y su estado.»
- **Origen:** `POBLACION_CATALOGO/validacion_manual`, secuencia del 2026-10-29, pregunta 2. Validado en real.
- **Resultado esperado:** 5 facturas sin `REJECTED`. La última vez: PROCESSED ×4 y PENDING ×1.
- **Evidencia que se verificará:** el paso SQL `atlas`; sus filas, comparadas con
  `SELECT invoice_number, status FROM public.invoices WHERE status <> 'REJECTED'`; la respuesta.
- **Criterio de aprobación:**
  - comunes;
  - exactamente 5 filas;
  - todas son filas de la referencia;
  - ninguna `REJECTED`;
  - la respuesta contiene el número y el estado de cada fila.

### C5b. Seguimiento, turno 2: total (solo si C5a pasa)

- **Pregunta:** «¿Y cuántas son en total?», en la misma conversación.
- **Origen:** la misma secuencia, pregunta 3. Validado en real.
- **Resultado esperado:** 18. Se conserva la exclusión y no se hereda el límite.
- **Evidencia que se verificará:**
  - la carga del historial (en memoria): el turno anterior está disponible;
  - el paso SQL y sus filas, comparadas con `SELECT COUNT(*) FROM public.invoices WHERE status <> 'REJECTED'`;
  - la respuesta.
- **Criterio de aprobación:** comunes; historial del turno anterior cargado; una fila con el valor de la
  referencia; la respuesta lo contiene.

Las referencias SQL usan la misma semántica de `<>` que el SQL esperado (las filas con estado NULL no cuentan). La
congelación registra las filas reales.

## Presupuesto

| | |
|---|---|
| Ejecuciones | **1** por turno (6 turnos) |
| Llamadas | **≤ 15 por turno** y **≤ 60 en total** |
| Tope | **1,50 USD en total**. Antes de cada llamada, el arnés compara lo gastado más el peor caso de esa llamada con el presupuesto restante |
| Llamadas previstas | SQL ≈ 7-9 por turno (1 Sol), ≈ 11-12 con reparación; Monday ≈ 3-5; RAG ≈ 2-4. Total ≈ 35-45 |
| Coste de referencia | E3b (2.ª repetición): 8 llamadas, 0,0596 USD, de las que Sol ≈ 0,03 por generación |
| Peor caso por llamada | Sol ≈ 0,50-0,58; mini ≈ 0,58-0,61 |
| **Esperado** | **≈ 0,25-0,45 USD**; hasta ≈ 0,6 con reparaciones o correcciones |
| Latencia | ≈ 1-2 min de carga de BGE-M3 + ≈ 3-6 min |

Gasto real acumulado: **9,15 USD**. Con el tope, como máximo 10,65.

## Reglas de parada

**Antes de la primera llamada** (lecturas gratuitas), la ejecución se detiene si:
- el código no es idéntico al congelado;
- alguna página de Confluence no está en su versión;
- alguna referencia (SQL, Monday o indexación de la página general) difiere de la congelada;
- la salida ya tiene contenido.

**En la congelación**, se rechaza si una referencia no puede decidir su caso: la página general no está indexada
como general, el filtro de Monday no tiene coincidencias o hay menos de 5 facturas no rechazadas.

**Durante la ejecución:**
- un límite del arnés (llamadas, presupuesto, modelo sin tarifa o `responses.create`) detiene ese turno y **todos
  los siguientes**, que no se ejecutan;
- un turno que falla sus criterios no detiene los casos independientes. C5b no se ejecuta si C5a no pasa;
- sin reintentos del SDK ni repeticiones; solo la reparación y la corrección de síntesis de producción (una
  cada una);
- sin cambios de código ni de criterios durante la prueba.

**Después:** si algo falla, se conserva la evidencia y se diagnostica antes de corregir o repetir.

## Evidencia que se guardará

Por turno: entradas y respuestas completas sin claves, log, respuesta y comprobaciones. Además, `resumen.json` con
las llamadas y el coste por turno, las cargas del historial, el SQL ejecutado y las consultas pendientes
capturadas.

## Uso (tras autorizar)

Con la clave de `prototype/.env`, mediante el lanzador habitual, sin mostrarla:
1. `comprobar_e4.py congelar --autorizado …\e4\congelado`: lecturas gratuitas de PostgreSQL y Monday; las páginas
   se copian de `congelado_r2`;
2. `comprobar_e4.py ejecutar --autorizado …\e4\ejecucion\salida …\e4\congelado`.

## Riesgos conocidos

- **Campo `aggregate`** (`../e3/repeticion_e3b/ejecucion_2/RESULTADO.md`): una dimensión marcada como métrica, sin
  `group_by`, no se detectaría. Ningún caso de E4 agrupa.
- **Variabilidad de los modelos:** una ejecución por turno no la mide.
- **C2 y C4 son nuevos en esta forma.** Si fallan, no son regresiones en sentido estricto: se diagnostican como
  casos nuevos.
