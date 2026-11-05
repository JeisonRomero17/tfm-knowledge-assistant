# Integración de la revisión 18 y validación del backend integrado (2026-11-05): resultado

**Autorización:**
- integración en una rama nueva desde el respaldo `514b02a`;
- operaciones documentadas sobre la base activa;
- una ejecución de `validar_integrado.py`, ≤ 150 llamadas y tope efectivo de 3,00 USD;
- sin fusión con `main`.

## Pasos realizados (en el orden preparado)

| Paso | Resultado |
|---|---|
| Rama `integracion/revision-18` desde `514b02a` | creada; `main` intacta en `dfb96de`; **sin commit de integración**, porque no pasaron todas las validaciones |
| Copia de los 36 ficheros y del subárbol `docs/…/revision_18` (973 ficheros) | sha256 de los 36 iguales al manifiesto; subárbol idéntico; ningún `.env` |
| Regresión sin red en `prototype` | **1270 pruebas, 1233 aprobadas, 37 archivadas, 0 fallidas** |
| Backend integrado frente a `congelado_r3` | idéntico (77 ficheros de `backend/`) |
| Modelos del proceso de validación | Sol medium en extracción, comprobación, generación SQL y síntesis; mini en el resto (igual que `congelado_r3`) |
| `create_documentary_rules_tables` | 2 tablas creadas |
| Backfill sin `--aplicar` y después con `--aplicar` | 36 por guardar y 0 omitidas; **36 guardadas** |
| Estado tras el backfill | `confluence_page_structure` 36, `documentary_rules` 0. Sin cambios en `knowledge_chunks` (89), `confluence_sync_pages` (36), `conversation_turns` (374) ni `monday_pending_queries` (42) |
| Arranque en 8001 | listo en 15,7 s; `GET /api/health` 200; detenido. El 8000 no se tocó: no había nada escuchando |

**Ajuste del arnés antes de ejecutar** (no de producción): C5b se omite, sin llamadas, si el turno de C5a no
queda persistido en `conversation_turns`. Pruebas sin red 8/8.

## Resultado de la validación: no pasa (7 de 8 turnos ejecutados; V2 omitido)

| Turno | Resultado | Llamadas | USD |
|---|---|---|---|
| V1 E6, 1.ª | **no pasa**: el paso SQL no se preparó (`analysis_preparation_failed`). Respuesta parcial solo documental, sin cifras | 5 | 0,0683 |
| V2 E6, caché | **no ejecutado** (V1 no pasa y no guardó reglas) | 0 | 0 |
| E3b | pasa 6/6: CLOSED 2, IN_PROGRESS 4, OPEN 4 | 8 | 0,0524 |
| C1 SQL atlas | pasa 9/9: 12 | 7 | 0,0539 |
| C2 SQL boreal | pasa 9/9: 101 | 7 | 0,0509 |
| C3 Monday | pasa 9/9: las 3 tareas de referencia | 3 | 0,0122 |
| C4 RAG general | pasa 10/10: Funcional, Técnica, Acceso, Datos | 2 | 0,0095 |
| C5a listado | pasa 11/11: 5 facturas no REJECTED | 9 | 0,0701 |
| C5b total | pasa 10/10: 18, sin LIMIT, con historial persistido | 8 | 0,0617 |

**Coste real: 0,3790 USD**, en 49 llamadas, sin paradas del arnés. Gasto real acumulado: **10,05 USD**.

### Caché e historial

- **Historial persistido: comprobado.** El turno de C5a quedó en `conversation_turns` antes de C5b (1 fila). C5b
  lo cargó desde la base (`[SCOPE REVIEW] same_selection`) y tras C5b la conversación tiene 2 filas. El conteo
  conservó `"status" <> 'REJECTED'` sin LIMIT y dio 18.
- **Caché de reglas: no comprobada en real.** V1 no llegó a generar SQL ni a la comprobación documental, así que
  no extrajo ni guardó reglas (`documentary_rules` sigue en 0) y V2 no se ejecutó. Tampoco se leyó en real ninguna
  estructura guardada. La persistencia de estructuras y reglas solo está validada en la base aislada (21/21).

### Ramas nuevas

- **`[SQL REPAIR FIELD REMOVAL ALLOWED]`: se activó en C5a. Primera validación real.**
  1. El plan de salida añadió otra vez `invoice_id` («5 facturas de Atlas»).
  2. La revisión lo señaló como no pedido.
  3. La reparación lo retiró, el backend lo permitió (`["invoice_id"]`) y la 2.ª revisión fue válida.
  4. Respuesta publicada.
- **`[ANALYSIS STATE REVIEW INCONCLUSIVE]`: no se activó** (C5b sin objeción). Sigue como limitación.

## Diagnóstico de V1 (sin corregir)

1. **Planificación correcta:** `rag_search` (cobalto) seguido de `sql_query` dependiente.
2. **Intérprete del estado** (gpt-5.4-mini, `AnalysisChange`):
   - **1.er intento:** la `population` incluía palabras no acreditadas («asignados», «soporte»), y la barrera
     léxica lo rechazó;
   - **corrección:** creó **dos ámbitos**, `scope_1` sobre `support.cases` (población, `priority`, `sla_rule`) y
     `scope_2` sobre `support.agents`, solo con la salida `agent_display`, y ejecutó ambos.
3. **Revisor del estado:** `valid=true`.
4. **Barrera determinista:** «Este paso necesita exactamente una población SQL», así que el paso queda
   `analysis_preparation_failed`.
5. **Resultado:** `status=success` con `partial_tool_failure`; la respuesta resume la regla del SLA desde la
   documentación, sin cifras.

**Clasificación:**
- **Fallo de regresión de E6**, que pasó en E3a, causado por la **variabilidad del intérprete del estado** (mini):
  convirtió el agente de salida en un segundo ámbito de ejecución. El revisor no lo detectó.
- **No lo causa la integración:** el backend es idéntico al validado; la vía `mode=new` del estado no cambió desde
  E3a (los cambios posteriores solo actúan en `same_selection`); la persistencia no intervino antes del fallo.
- **El sistema falló de forma controlada.**

**Opciones** (no aplicadas; requieren tu decisión):
1. **Una ejecución adicional de V1 + V2** (≈ 1,0 USD, tope 3,00) para ejercitar la caché, aceptando la variabilidad.
   Puede volver a fallar igual.
2. **Diagnóstico de diseño, sin llamadas.** Cuando el paso SQL tiene un único fragmento y un ámbito añadido solo
   contiene criterios de salida (`output`), esa salida pertenece al ámbito con población y no debería ejecutarse
   aparte. Sería un cambio en la preparación del estado, con pruebas sobre esta respuesta grabada.
3. **Probar la caché desde el frontend con E6.** Mismo riesgo de variabilidad, y el coste lo asumes tú.

## Pendiente

- **Caché y estructuras en real:** según la opción que elijas.
- **Commit en `integracion/revision-18`:** cuando decidas. La rama tiene los cambios integrados sin confirmar.
- **Fusión con `main`:** no autorizada.
- **Escrituras realizadas en la base activa:**
  - 2 tablas;
  - 36 estructuras;
  - 8 turnos en `conversation_turns` (de 374 a 382), en 7 conversaciones; sus `conversation_id` están en
    `salida/resumen.json`;
  - ninguna consulta pendiente nueva;
  - ninguna regla.

  Datos de negocio y Confluence: sin cambios.
