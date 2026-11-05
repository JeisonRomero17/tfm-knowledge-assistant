# E6, revisión 8: validación real única

Una sola ejecución, desde el frontend, en una **conversación nueva**. Si falla,
no se repite: se conserva el primer fallo con sus logs antes de proponer
cambios.

## Precondiciones

- **Backend:** el uvicorn del puerto 8000 debe estar ejecutando el código
  actual.
  - La última modificación de `sql_semantic_validator_service.py` fue hoy a
    las 11:45 (hora local); la de `sql_service.py` y `text_to_sql_service.py`,
    a las 10:39.
  - Comprueba en su consola que `Application startup complete.` aparece
    **después** de esas horas. Si no, reinícialo sin cambiar opciones.
- **Una ejecución:** anota la hora local aproximada en que envías la
  pregunta.

## Pregunta exacta

> Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han incumplido su SLA por cada agente asignado? Muestra el nombre del agente e incluye los casos sin agente como «Sin asignar».

## Qué entregar

1. La respuesta JSON completa.
2. **Todo el log** desde `[API] Solicitud recibida` hasta `[API] Respuesta
   validada`, sin recortar. En especial:
   - `[ANALYSIS STATE]`;
   - `[SQL GENERATION MODE]`;
   - cada `[SQL CANDIDATE]`;
   - cada `[SQL SEMANTIC REVIEW]` (incluye `sql_lines` con `code` y los
     fragmentos reconstruidos);
   - `[SQL OPERATION REVIEW]`;
   - `[SQL REPAIR REQUEST]`, `[SQL REPAIR CANDIDATE]` y `[SQL REPAIR FAILED]`,
     si aparecen;
   - `[SQL DIAGNOSTICO]`;
   - `[RESULT SIZE]`;
   - `[SYNTHESIS …]`.
3. La hora local aproximada del envío.

## Cómo se analizará (sin llamadas de pago)

| # | Criterio | Evidencia | Cumple si |
|---|---|---|---|
| A | Se ejecutó el SQL | `[SQL DIAGNOSTICO]` con `rows`; paso SQL `success` | Hay resultado SQL. **No** basta `status=success`: con `partial_tool_failure` o sin resultado SQL, la prueba falla. |
| B | Referencias válidas en cada intento | Cada `[SQL SEMANTIC REVIEW]` y `[SQL OPERATION REVIEW]` | Sin `Evidencia del revisor` ni `Evidencia SQL no verificable`. El `candidate_id` es el del candidato de **ese** intento (`sql_candidate` sobre el `[SQL CANDIDATE]`). `code` está presente y se resuelve como código. |
| C1 | SLA documentado | SQL ejecutado | CLOSED: `closed_at - created_at`. OPEN/IN_PROGRESS: `CURRENT_TIMESTAMP - created_at`. Sin `ELSE` que extienda una fórmula. Comparación estricta `> 8 horas`. |
| C2 | Prioridad HIGH | SQL ejecutado | `priority = 'HIGH'` |
| C3 | Identidad de agrupación | SQL ejecutado | Agrupa por la clave del agente (`assigned_agent_id`) y por el nombre, no por la etiqueta |
| C4 | Etiqueta «Sin asignar» por la ruta I3 | `comprobar_ruta_i3.py` sobre `generated_sql` | `exercises_i3=true`. Con `COALESCE` u otra forma, I3 no queda ejercitado. |
| D | Conteos | `herramientas/referencia_sla_lectura.py`, ejecutado justo después | Mismo conteo por clave de agente. El instante es comparable si `open_cases_near_threshold` = 0 en la ventana que cubre el desfase. |

**Referencia independiente.** La ejecuto yo al recibir los logs: solo
lectura, sin coste de LLM.

- Aplica a mano las reglas documentadas, con la misma conexión y la misma
  zona horaria de sesión que el backend.
- Ensayo previo (`referencia_ensayo_previo.json`, 17:01 UTC):
  - 10 casos HIGH incumplidos (agentes 2, 4 y 6);
  - 0 casos sin agente;
  - 0 casos frontera en ±120 min;
  - HIGH solo en CLOSED, OPEN e IN_PROGRESS.

## Lo que esta ejecución no puede acreditar

- **La rama «Sin asignar»:** hay 0 casos HIGH sin agente, así que no aparecerá
  en el resultado. Esa rama queda cubierta solo por las pruebas locales
  (`../revision_4/SEMANTICA.md`).
- **La diferencia entre `ELSE` y ramas explícitas, por conteos:** no hay
  casos HIGH en otros estados, así que darían el mismo número. Solo la
  distingue el criterio C1 (estructura del SQL) y la barrera.
- **Una garantía general:** es una sola ejecución y depende del modelo.

## Si falla

- Se registra el primer fallo con sus logs exactos, sin repetir la consulta.
- Se clasifica la etapa: generación, barrera, cita del revisor (referencia o
  `code`), revisión semántica, reparación, ejecución o síntesis.
- Las propuestas se presentan después, sin aplicarlas.

## Resultado (2026-10-29): fallida antes de generar SQL

Trace `7bce64a8f44d`, conversación `7bd2a8f3-7f33-4897-a9c4-431416757c67`.

- **Fallo:** `partial_tool_failure`; solo respondió la parte documental.
- **Etapa:** la revisión previa de predicados rechazó un candidato
  `universal` con dependencias.
- **Criterios:** no se alcanzó ninguno (A, B, C1–C4 y D). Tampoco se ejecutó
  la referencia independiente.
- **Análisis y corrección:** `../revision_9/README.md`.
