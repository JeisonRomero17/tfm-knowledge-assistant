# Salida de la petición frente a criterios de selección

Estado: implementación local probada con servicios simulados y **validada en
ejecución real** en el caso reportado (detalle en
`docs/revisiones/E5_R1/COMPROBACIONES.md`):

- **Listado (trace `9dc7ebf9b95a`):** el intérprete declaró el orden y el
  límite como `kind=output` en una sola clave (`order_and_limit`). El revisor
  aprobó en el primer intento, sin necesidad de reparación. Los criterios
  quedaron solo con `population` y el SQL aplicó `ORDER BY … DESC LIMIT 3`.
- **Conteo de seguimiento (trace `2454c131c1e0`):** `follow_up` sin cambios,
  sin `request_output` heredado y con `COUNT(*)` sin `LIMIT`.

Sin validar en real:

- la promoción de "de esas" a subconjunto;
- un filtro real combinado con orden y límite;
- la reparación con conservación de modo (en la ejecución real no hizo falta
  reparar).

## Fallo observado en la comprobación real B

1. El Planner produjo un listado ordenado y limitado.
2. `[ANALYSIS STATE]` guardó el orden y el límite como criterios vigentes
   (`issue_date_order`, `result_limit`). Solo se rechazaban claves de salida
   con nombres reservados (`PRESENTATION_KEYS`), y el intérprete no tenía otro
   sitio donde declarar la salida.
3. El revisor rechazó `population` por no incorporar la fecha ni la cantidad,
   aunque reconoció que no eran filtros de pertenencia.
4. La reparación terminó con "La corrección cambió el tipo de solicitud sin
   resolver los criterios."

**Causa de 4, contrastada con el log real.**

- **Qué confirma el log:** ese error solo se produce en
  `AnalysisStateService.resolve`. El log no contiene un segundo
  `[ANALYSIS STATE] Decisión` porque la comprobación de modo se ejecuta antes
  de imprimirla. Por tanto, el segundo intento devolvió un modo distinto de
  `new`, sin análisis vigente (conversación nueva) y sin `selection_policy`.
- **Reproducción sobre el módulo anterior al ajuste** (reconstruido
  deshaciendo solo estas ediciones), con la decisión y el rechazo copiados del
  log y el LLM simulado:
  - Tanto un segundo intento `follow_up` como uno `clarify` producen el mismo
    error y el mismo log.
  - El mensaje de reparación no pedía conservar `mode=new`, y sí incluía "si
    solo pide listar … devuelve `changes=[]` o `scopes=[]` en un seguimiento".
- **Qué sigue sin confirmar:** si el modelo respondió `follow_up` o `clarify`.
  El primero es coherente con esa instrucción. Ahora se registra la decisión
  rechazada: `[ANALYSIS STATE] Corrección rechazada por cambio de modo (A -> B)`.
- **Origen del rechazo:** el revisor rechazó `population` aunque reconoció
  que `issue_date_order` y `result_limit` no eran filtros. La causa es que el
  orden y el límite estaban dentro de `criteria`, y no había ningún canal para
  declararlos como salida.

## Corrección

- **Separación por tipo.** `CriterionChange.kind` distingue `membership`
  (qué registros pertenecen; se conserva) de `output` (orden, cantidad
  mostrada, columnas, agrupación o formato de la petición actual). Si el
  modelo no lo declara, el valor por defecto es `membership`.
- **Dónde va la salida.** `merge_analysis_change` guarda `output` en
  `state["request_output"][scope_id]`, nunca en `criteria`. Requisitos:
  - `action=set`, con descripción y cita literal.
  - Los números de la salida deben aparecer en su cita.
  - No puede sustituir un criterio vigente.
  - Solo se acepta para ámbitos que se ejecutan.
  - Las claves reservadas siguen rechazadas como `membership`.
- **Cómo llega a SQL.** La salida llega por la pregunta del paso, porque su
  cita es literal en el fragmento. `bind_analysis_criteria` lo comprueba y no
  la incluye en el JSON de criterios.
- **Sin herencia.** Solo se guarda la salida del turno actual.
  `_prepare_sql_steps` no la arrastra, ni siquiera en turnos sin SQL. El
  intérprete y el revisor reciben la salida anterior como
  `previous_request_output`, que es una referencia y no un criterio.
- **Subconjuntos ordenados como selección.** Un subconjunto ordenado y limitado
  es `membership` en dos casos:
  - El usuario lo define expresamente como conjunto de trabajo.
  - Un seguimiento se refiere a los registros mostrados. En ese caso,
    `validate_numeric_change` acepta los números de esa salida anterior; sin
    ella, sigue rechazándolos.
- **Revisor.** Recibe `candidate_analysis.request_output`. La regla general
  le indica que no exija la salida en `population` y que rechace solo:
  - una salida que en realidad sea un filtro;
  - un criterio que solo ordena o limita sin que se haya definido
    expresamente un subconjunto.
- **Reparación.** El mensaje indica el modo que debe conservarse:
  - `mode=new` sin análisis vigente;
  - `follow_up→new` sin análisis vigente, como antes;
  - `follow_up` bajo `selection_policy`, como antes;
  - el mismo modo en el resto de casos.

  La instrucción de "listado como seguimiento" solo aparece si existe un
  análisis vigente. La validación de cambios de modo no permitidos se
  mantiene.

Los prompts solo contienen reglas generales. El caso reportado (facturas de
Atlas) aparece únicamente en `verificar_salida_peticion.py`.

## Archivos

- `backend/app/services/analysis_state_service.py`
- `backend/app/services/orchestrator_service.py` (`_prepare_sql_steps`)
- `verificar_salida_peticion.py` (nueva hoja de la cadena)
- `CLAUDE.md`

## Pruebas (servicios simulados)

El recorrido integrado ejecuta el código real de
`OrchestratorService._prepare_sql_steps`, `AnalysisStateService.resolve`,
`bind_analysis_criteria`, `build_sql_request_payload`/`build_sql_messages` y
`compile_structured_query`. Las respuestas del intérprete y del revisor están
simuladas. No hay LLM, base de datos ni servicios externos.

1. **Listado nuevo con orden descendente y límite:**
   - `criteria` contiene solo `population`.
   - La salida va en `request_output`, y el revisor la recibe separada.
   - La pregunta enviada a SQL contiene orden y límite.
   - Los mensajes de SQL no contienen esas claves como criterios.
2. **Conteo de seguimiento:**
   - Mismos criterios y sin `request_output`.
   - El SQL compilado es un `COUNT(*)` sin `LIMIT`.
   - Un turno sin SQL descarta la salida anterior.
3. **Filtro real, orden y límite:**
   - Se conserva `status`, y la salida queda separada.
   - El conteo posterior aplica `status = 'REJECTED'` sin `LIMIT`.
4. **Reparación:**
   - La decisión del caso reportado (orden y límite como criterios, rechazada
     por el revisor) se repara con `mode=new`.
   - Un cambio `new→follow_up` sin análisis vigente sigue rechazado.
   - `follow_up→new` sigue permitido.
   - Un seguimiento con análisis vigente conserva `follow_up`.

Pruebas adicionales:

- promoción de "de esas" a subconjunto (y su rechazo sin una salida anterior);
- subconjunto de trabajo definido expresamente;
- validaciones del contrato de salida;
- consulta enlazada sin la salida declarada.

Desde `prototype/`:

```powershell
..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . verificar_salida_peticion.py
..\.venv\Scripts\python.exe -I docs\revisiones\E5_R1\herramientas\run_offline.py . docs\revisiones\E5_R1\herramientas\run_all_verificar.py
```

Último resultado: 594 pruebas correctas en ambas ejecuciones (581 previas más
13 nuevas, una de ellas con la decisión y el rechazo exactos del log real).

## Garantías y límites

- **Deterministas:**
  - La salida nunca entra en `criteria` ni en el contrato SQL, y no se hereda.
  - Su cita debe llegar a la consulta SQL.
  - Las cantidades inventadas se rechazan.
  - Los cambios de modo no permitidos siguen rechazados.
- **Dependen del modelo:**
  - Que el intérprete declare `kind` correctamente.
  - Que el revisor detecte un filtro real declarado como `output`.

  Si el modelo no declara `kind`, se trata como `membership` y el revisor lo
  audita como antes.
- **Bajo `selection_policy=same_selection`** con auditoría reutilizable no hay
  revisión semántica, igual que antes. La salida declarada no altera la
  comparación exacta de criterios.
