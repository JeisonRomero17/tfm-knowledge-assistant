# E6, revisión 10: análisis del fallo real 16d17b837188 (sin cambios de código)

Estado a 2026-10-29:

- **Ejecución fallida** (parcial; no se ejecutó SQL).
- **E6:** sin validación real completa.
- **Este documento:** analiza y propone. No se ha aplicado ninguna corrección.

## 1. Primer fallo (conservado)

Conversación `936132cc-247f-435d-8fb7-d752e3a0372d`, trace `16d17b837188`.
Registro literal de candidatos y revisiones:
`herramientas/registro_16d17b837188.json`.

| Etapa | Resultado |
|---|---|
| Revisión previa de predicados | `selection` por `priority`. Formalmente correcta y, en este caso, también semánticamente: el objetivo depende de la prioridad fijada. |
| Generación (modo `sql`), candidato 1 | Criterios acreditados, referencias `code` válidas. La barrera lo rechaza por `ORDER BY agent_name`: reutiliza el alias de la etiqueta. **Rechazo justificado.** |
| Reparación, candidato 2 | Barrera aceptada; criterios acreditados; referencias `code` válidas. |
| Revisión de operación del candidato 2 | `valid=false`, con cinco errores. Ninguno es del backend: dos son texto libre del revisor y tres se derivan de sus banderas. |
| Ejecución SQL y síntesis de los datos | No se alcanzaron (`[SQL REPAIR FAILED]`, `[ORCH STEP ERROR] … ValueError … tool_execution_error`). |

**Contraste de solo lectura** (`contraste_lectura.json`): ejecuté el candidato 2
rechazado y la referencia independiente.

- **Resultado:** el candidato 2 da 4, 3 y 3 para los agentes 2, 4 y 6, igual
  que la referencia.
- **Instante:** 0 casos frontera en ±120 minutos.
- **El rechazo descartó un resultado correcto.** Esto **no** valida el
  sistema, porque el sistema no ejecutó ese SQL.

## 2. Reproducción local (`analisis.txt`, `herramientas/analisis_16d17b837188.py`)

1. **Referencias `code`:** las seis referencias de las dos revisiones de
   criterios son válidas, con el `candidate_id` de cada intento.
2. **Barrera:** el candidato 1 se rechaza por la reutilización del alias; el
   candidato 2 se acepta.
3. **Revisión de operación registrada:** reproducida con la validación real,
   da los mismos cinco errores. Ninguno es una comprobación determinista
   propia del backend.
4. **Semántica con datos de prueba** (SQLite; solo se traduce la aritmética de
   fechas). Se incluyen agentes homónimos, un agente llamado «Sin asignar»,
   un caso sin agente, `closed_at` NULL, `closed_at` anterior a `created_at`,
   un estado `RESOLVED`, exactamente 8 horas, prioridad MEDIUM y un caso
   abierto de 1 hora.
   - **Ambos candidatos coinciden por clave de agente** con la regla
     documental escrita a mano.

## 3. Clasificación de cada objeción

| # | Objeción | Clase | Fundamento |
|---|---|---|---|
| 1 | Identidad: «agrupar por `oc.assigned_agent_id` y `a.agent_name` no preserva la identidad» (texto libre y `preserved=false`) | **Falso positivo del revisor** | Ver la nota siguiente. |
| 2 | Ordenación: «la solicitud pide listar por agente; `ORDER BY a.agent_name` no respeta el criterio» | **Falso positivo del revisor** | La pregunta **no pide ningún orden**: «por cada agente» es agrupación. El prompt solo exige respetar el orden solicitado. `ORDER BY a.agent_name` usa una columna cualificada de la agrupación (no el alias), no cambia la población ni los grupos y no reutiliza la etiqueta (la barrera lo acepta). No incumple ningún requisito literal. |
| 3 | Fechas ausentes (`missing_data` rechazado) | **Falso positivo para esta operación**; representación implícita | Ver la nota siguiente. |
| 4 | Fechas inconsistentes y `ELSE FALSE` (`inconsistent_data` rechazado) | **Falso positivo para contar incumplidos; defecto latente para clasificar** | Ver la nota siguiente. |

**Nota a la objeción 1 (identidad).**

- **Linaje:** el CTE `overdue_cases` proyecta `c.assigned_agent_id` desde
  `support.cases c` sin transformarla.
- **Relación autorizada:** `support.cases.assigned_agent_id →
  support.agents.agent_id` (FK del esquema).
- **Agrupación:** el `GROUP BY` principal incluye la clave
  (`oc.assigned_agent_id`), así que la partición separa agentes.
- **Con datos:** dos agentes «Ana» (1 y 2) dan dos grupos (1 y 2 casos). El
  caso sin agente (clave NULL) y un agente llamado «Sin asignar» (clave 3)
  también dan grupos distintos.
- **Lo que sí es ambiguo es la presentación:** las etiquetas visibles pueden
  coincidir. El usuario pidió el nombre, no la clave, y la pauta vigente no
  exige mostrarla.

**Nota a la objeción 3 (fechas ausentes).**

- CLOSED con `closed_at` NULL da una comparación NULL, `is_overdue` NULL y
  `WHERE` lo excluye: no se cuenta como incumplido.
- Es lo que exige la regla («no puede determinarse»), aplicado a contar
  incumplimientos.
- El candidato 1 lo hacía explícito (`closed_at IS NOT NULL`); el 2, por la
  lógica de tres valores.
- En la base activa hay 0 casos así.

**Nota a la objeción 4 (fechas inconsistentes y `ELSE FALSE`).**

- `closed_at < created_at` da FALSE; `RESOLVED` (sin regla) da FALSE por el
  `ELSE`.
- **Para contar incumplidos** (`WHERE is_overdue`), FALSE y NULL excluyen
  igual: el resultado coincide con la regla.
- **Para clasificar cumplimiento** (`NOT is_overdue`), los casos 7
  (inconsistente) y 8 (`RESOLVED`) contarían como «cumple», cuando la regla
  dice «indeterminado».
- **La equivalencia solo vale para contar o seleccionar incumplidos.**
- En la base activa hay 0 casos inconsistentes y 0 HIGH en otros estados.

### Defectos del SQL frente a defectos del revisor

**Del SQL:**

- **Candidato 1:** `ORDER BY agent_name` sobre el alias. Lo rechaza la barrera
  (limitación deliberada).
- **Candidato 2:** ningún defecto para la operación pedida.
  - **Imprecisión latente:** `is_overdue` mezcla «no incumple» con
    «indeterminado» (`ELSE FALSE` y la comparación inconsistente). Sería
    incorrecto si se negara o se usara para clasificar.

**Del revisor de operación:**

- las objeciones 1 y 2 (falsos positivos; la 1 contradice la pauta vigente
  sobre la clave en la partición, la 2 inventa un orden);
- las objeciones 3 y 4 aplicadas a una operación de conteo, donde el
  tratamiento documental se cumple.

**Del backend:** ninguna comprobación determinista falló. Con un revisor que
devuelve `valid=false`, `preserved=false` y aspectos `rejected`, el backend
rechaza siempre. Es la política vigente: un rechazo del revisor nunca se anula.

**Coste:** la única reparación se gastó en un defecto justificado (el alias),
y el candidato reparado, correcto para la operación, fue rechazado por el
revisor.

## 4. Corrección mínima propuesta (no aplicada)

Sin excepciones de negocio, sin llamadas ni reintentos nuevos, y sin anular
rechazos del revisor.

**P1. Hecho determinista de identidad para el revisor.**

- **Qué calcula el backend:** el linaje de cada columna del `GROUP BY`
  principal. Si es una columna base, o una columna proyectada **sin
  transformar** por un CTE o subconsulta de un solo nivel, y coincide con la
  FK autorizada hacia la PK de la entidad agrupada (o con esa PK), registra
  `identity_key_in_partition`: por ejemplo,
  `oc.assigned_agent_id ← support.cases.assigned_agent_id → support.agents.agent_id`.
- **Cómo se usa:** el hecho se añade al contrato de la revisión de operación
  como dato verificado. **No sustituye** al revisor: si este devuelve
  `preserved=false`, se sigue rechazando.
- **Cuándo no se calcula:** si el linaje no es inequívoco (transformación,
  varias fuentes, `UNION`, varios niveles), no se emite ningún hecho.
- **Pruebas:**
  - **El hecho se emite en estos casos:**
    - agentes homónimos con la clave en `GROUP BY` (dos grupos);
    - clave a través de un CTE;
    - clave directa.
  - **El hecho no se emite en estos casos:**
    - agrupación solo por el nombre o por la etiqueta;
    - clave transformada (`COALESCE(c.assigned_agent_id, 0)`);
    - CTE con otra tabla;
    - columna homónima de otra tabla.
  - **El rechazo del revisor se conserva:** reproducir la revisión registrada
    sigue rechazando (`preserved=false`).

**P2. Ordenación no solicitada.** Una frase en `ORDENACIÓN Y EMPATES`: si la
pregunta no pide un orden, un `ORDER BY` sobre columnas de la salida o de la
agrupación es presentación y no se rechaza. Complementa la regla vigente (que
solo exige el orden solicitado) y no la contradice.

- **Pruebas:** la frase está en el prompt, y siguen intactas las pruebas que
  rechazan un orden contrario al pedido.

**P3. Fechas ausentes e inconsistentes en `formula_checks`.** Precisar la
pauta vigente («comprueba la consecuencia efectiva»):

- en un predicado que solo selecciona o cuenta incumplimientos (`WHERE`,
  `HAVING`, `FILTER`), un resultado NULL por fecha ausente y un FALSE por
  inconsistencia o por rama residual excluyen el caso, como exige «no puede
  determinarse»;
- si el resultado clasifica (cumple / incumple), se niega o se proyecta como
  valor, debe distinguir indeterminado (NULL) de falso.

**Pruebas:** con los datos de `analisis.txt`:

- la equivalencia vale para contar;
- para clasificar no: los casos 7 y 8 aparecerían como «cumple»;
- la frase está en el prompt.

**P4. Pendiente separado (no forma parte de este fallo).** La barrera acepta
`ELSE FALSE` porque no atribuye ninguna fórmula. Si ese resultado se proyecta
como columna y luego se **niega**, la rama residual pasaría a contar como
verdadera. Es un riesgo de E6, que se documenta. Cerrarlo de forma
determinista exigiría seguir el uso del valor fuera del CASE; se propone
estudiarlo aparte.

### Lo que la propuesta no garantiza

- **P1, P2 y P3 siguen dependiendo del revisor LLM.** Reducen las causas de
  los falsos positivos observados, pero no impiden que el revisor rechace
  igualmente: su rechazo no se anula.
- **Alternativa no propuesta:** un cambio mayor, como hacer determinista la
  acreditación de identidad, exigiría decidir si una prueba determinista
  puede prevalecer sobre `preserved=false` (hoy, no). Es una decisión de
  diseño que corresponde al responsable.
- **El modo formalmente coherente pero semánticamente incorrecto** de la
  revisión previa sigue siendo una limitación abierta (revisión 9).

## Archivos

- `analisis.txt`: reproducción local completa.
- `contraste_lectura.json` y `referencia_lectura.json`: contraste de solo
  lectura en la base activa.
- `herramientas/registro_16d17b837188.json`: registro literal.
- `herramientas/analisis_16d17b837188.py`.
- `herramientas/contraste_candidato_lectura.py`.
