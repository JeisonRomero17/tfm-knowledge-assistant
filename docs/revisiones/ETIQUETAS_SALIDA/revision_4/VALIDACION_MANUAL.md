# E6 I3: validación manual única

Pendiente; requiere autorización, porque hace llamadas de pago (planner,
estado de análisis, RAG, SQL y síntesis). Se ejecuta una sola vez y, si falla,
no se repite.

## Condiciones para ejercitar I3

La barrera `CASE` solo actúa si el ámbito tiene un criterio
`origin=documentation`. Por eso la pregunta combina una regla documentada
(el SLA de Cobalto, ya usado en las rondas reales) con la etiqueta de los
casos sin agente.

## Pregunta (conversación nueva)

> Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».

## Qué debe aparecer para que cuente como ejercicio de I3

En el log (`[ANALYSIS STATE]`, `[SQL GENERATION MODE]`, `[SQL DIAGNOSTICO]`):

1. **Criterio documental vigente:** un criterio `origin=documentation` (la
   regla del SLA) en el estado de análisis.
2. **Ruta SQL completa:** `[SQL GENERATION MODE] sql`, no `structured`.
3. **La expresión exacta como elemento de la proyección principal:**
   `CASE WHEN <c>.assigned_agent_id IS NULL THEN '<texto>' ELSE <a>.agent_name END`
   [`AS <alias>`].
   - Una sola rama.
   - Etiqueta de texto.
   - `<c>` es el alias de `support.cases` y `<a>` el de `support.agents`.
4. **La unión exacta:**
   `LEFT [OUTER] JOIN support.agents <a> ON <a>.agent_id = <c>.assigned_agent_id`
   (o con la igualdad invertida), sin otras condiciones en el `ON`.
5. **Sin reutilización:**
   - el alias de la etiqueta no aparece sin cualificar en `ORDER BY`,
     `GROUP BY`, `HAVING` ni `WHERE`;
   - sin posiciones (`GROUP BY 1`) ni `DISTINCT`;
   - la agrupación usa `<c>.assigned_agent_id` y `<a>.agent_name`, no el
     `CASE`.
6. **Ejecución:** `status=success`, sin `[SQL COMPILE FAILURE]` ni el mensaje
   "Cobertura estructural". Si hubo reparación (`sql_repaired=true`), el SQL
   ejecutado debe seguir conteniendo la expresión del punto 3.

**No ejercitan I3:**

- `COALESCE(<a>.agent_name, 'Sin asignar')`, que es otra ruta y otra
  semántica (`SEMANTICA.md`);
- `CASE … ELSE <c>.assigned_agent_id END` o cualquier residuo identidad;
- omitir la etiqueta;
- `INNER JOIN`;
- un `ON` con más condiciones;
- la ruta estructurada;
- una ejecución sin criterio documental.

Si el SQL no cumple los puntos 1 a 6, el resultado se registra como "no
ejercitó I3", sea cual sea el estado de la respuesta.

## Comprobación posterior (local, sin coste)

1. Copia `generated_sql` de `[SQL DIAGNOSTICO]` a un archivo de texto.
2. Ejecuta:

   ```powershell
   ..\.venv\Scripts\python.exe -I docs\revisiones\ETIQUETAS_SALIDA\revision_4\herramientas\comprobar_ruta_i3.py <sql.txt>
   ```

3. Debe dar `barrier=accepted`, una entrada `related_column_residual` y
   `exercises_i3=true`. Con `COALESCE` da `exercises_i3=false`, aunque la
   barrera lo acepte; lo comprobé con dos ejemplos.

## Qué no podrá acreditar

- **La etiqueta en el resultado:** hoy hay 0 casos sin agente
  (`metadatos_fk_support.json`), así que la rama `'Sin asignar'` no se
  activará con los datos actuales. Se valida la ruta (generación, barrera,
  revisión y ejecución), no la presentación de la etiqueta.
- **Un resultado vacío** (ningún HIGH incumplido) también ejercita la ruta si
  el SQL cumple los puntos 1 a 6.
- **Los casos 3 y 4** no existen en la base activa (FK validada y
  `agent_name` NOT NULL). Su semántica solo está probada localmente.
- **Una sola ejecución:** que el generador produzca esta forma depende del
  modelo.

## Qué entregar

- La respuesta JSON.
- Las líneas del log desde `[API] Solicitud recibida` hasta `[API] Respuesta
  validada`, como mínimo:
  - `[ANALYSIS STATE]`;
  - `[SQL GENERATION MODE]`;
  - `[SQL DIAGNOSTICO]` (`generated_sql`, `sql_repaired`);
  - `[SQL OPERATION REVIEW]`;
  - cualquier `[SQL COMPILE FAILURE]` o `[SQL REPAIR …]`.

## Resultado de la primera ejecución (2026-10-29): fallida

Solo respondió la parte documental y el paso SQL falló, así que no se
ejecutó SQL. La generación ordenó por el alias de la etiqueta y la única
reparación conservó ese orden. Análisis y corrección:
`../revision_5/README.md`. La pregunta y los criterios de este documento
siguen vigentes para la repetición.
