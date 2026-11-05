# E6, revisión 14: preparación de una única validación real

Estado a 2026-10-30: **preparada; pendiente de ejecución por el usuario**.

- Yo no hago llamadas al LLM.
- La consulta no se repite automáticamente.

## Pregunta (conversación nueva en el frontend)

> Según el SLA documentado de Cobalto, ¿cuántos casos de prioridad HIGH han
> incumplido su SLA por cada agente asignado? Muestra el nombre del agente e
> incluye los casos sin agente como «Sin asignar».

## Comprobaciones previas (sin LLM)

| Comprobación | Resultado |
|---|---|
| El backend carga el código actual | `uvicorn … --reload` en 127.0.0.1:8000. El proceso que sirve (PID 23372) arrancó el 2026-10-29 a las 19:44:41, después del último cambio del backend (`sql_validator.py`, a las 19:44:28; horas locales). `GET /openapi.json` respondió HTTP 200 |
| Base | 127.0.0.1:5433 accesible |
| Regresión local | 1074 de 1074 (revisión 13 y AUTORIZACION_TABLAS) |
| Documentación indexada | «Cobalto - Gestión de SLA», versión 6, con 3 fragmentos (`../revision_12/publicacion_sla/`) |
| Referencia v6 de partida (solo lectura) | `referencia/antes.json`: **10 incumplidos** (claves 2: Luis Mendoza 4; 4: Diego Salazar 3; 6: José Castro 3). 0 casos sin agente, 0 indeterminados y 0 casos abiertos en ±120 min del umbral |

## Herramientas preparadas (solo lectura, sin LLM)

- **`../revision_12/referencia_v6/referencia_sla_v6_lectura.py datos <salida>`**:
  la referencia independiente. Se ejecuta otra vez justo después de la
  consulta real (`referencia/despues.json`).
- **`herramientas/comparar_sql_ejecutado.py <sql> <salida>`**: compara el SQL
  que ejecutó el sistema, copiado tal cual del registro, con la referencia v6:
  - **sobre los datos actuales:** por etiqueta;
  - **sobre los 30 casos de la matriz:** un caso por ejecución, en sesiones
    UTC y America/Lima. Los casos no tienen agente, así que también se ejerce
    la etiqueta «Sin asignar».
- **Validación de la herramienta:**
  - SQL corregido de la revisión 13: datos iguales, y 30/30 en las dos zonas;
  - candidato registrado de `c7e2c0b7f2df`: desacuerdos E17, E18 y L4 en UTC,
    y además E7, E25 y L1 en America/Lima, igual que el diagnóstico de la
    revisión 13.

## Qué se revisará con el JSON y los logs

1. **Ejecución:** hubo ejecución SQL (`[SQL DIAGNOSTICO]`) y no hay
   `partial_tool_failure` ni pasos fallidos. `status=success` no basta.
2. **Condiciones documentales** (`[SQL DOCUMENTARY CONDITIONS]`):
   - estado de cada condición y cobertura del texto;
   - `extraction_exhaustiveness` sigue `not_demonstrated`;
   - si la reparación se usó, qué defectos recibió.
3. **Identidad del agente:** el `GROUP BY` usa la clave del agente
   (`grouping_identity`); se registra cualquier contradicción resuelta por
   prueba o por política.
4. **«Sin asignar»:** cómo se etiqueta la clave nula. **Con los datos actuales
   no hay casos sin agente:** solo la matriz ejerce esa rama.
5. **Comparación en solo lectura:** el SQL ejecutado frente a la referencia v6,
   sobre los datos actuales y sobre los 30 casos.
6. **Separar lo observado de lo probado:** qué ramas se observan con los datos
   actuales (hoy solo incumplidos de CLOSED, OPEN e IN_PROGRESS) y cuáles solo
   cubren las pruebas locales y la matriz (fechas futuras o ausentes,
   duraciones negativas, estados sin regla, `closed_at` en abiertos, zona
   horaria y «Sin asignar»).

## Segundo intento, tras C1 y C2 (preparado el 2026-10-30)

**Primer intento:** `d05d7ef08825` falló en la preparación del estado
(`diagnostico_d05d7ef08825/`). C1 y C2 se implementaron después
(`citas_salida/`; 1084/1084).

**Comprobaciones previas:**

- **Backend:** el proceso que sirve (PID 22360) arrancó a las 20:06:51,
  después del último cambio (`analysis_state_service.py`, a las 20:04:58;
  horas locales). `GET /openapi.json` respondió HTTP 200 y la base
  (5433) está accesible.
- **Referencia v6 de partida** (`referencia/antes_c1c2.json`): 10 incumplidos
  (claves 2: 4; 4: 3; 6: 3). 0 casos sin agente, 0 indeterminados y 0 casos
  frontera.

**Orden de la revisión cuando lleguen el JSON y los logs:**

1. **Preparación del estado y citas de salida:**
   - `[ANALYSIS STATE]`: decisiones, rechazos y, si lo hubo, el mensaje con
     key, kind y cita;
   - la cita de cada salida: tramo continuo o una key por parte;
   - `request_output`: agrupación, nombre e inclusión «Sin asignar».
2. **Solo si supera esa etapa:**
   - recorrido SQL (candidatos, barrera, reparación) y
     `[SQL DOCUMENTARY CONDITIONS]`;
   - identidad del agente;
   - comparación del SQL ejecutado con `herramientas/comparar_sql_ejecutado.py`
     (datos actuales y matriz caso a caso, en UTC y en America/Lima);
   - referencia v6 justo después.
3. **Distinguir** lo observado en los datos actuales de las ramas que solo
   cubren las pruebas locales y la matriz.

## Si falla

- Se conserva la ejecución como fallida, con su trace.
- Se diagnostican la etapa y la causa antes de tocar código.
- No se repite la consulta.
