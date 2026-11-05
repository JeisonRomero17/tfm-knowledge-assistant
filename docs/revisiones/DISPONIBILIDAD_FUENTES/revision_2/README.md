# E1, revisión 2: clasificación, propagación, latencia y fallos inyectados

Estado: probado mediante integración con fallos inyectados en el transporte
HTTP del proceso de pruebas (aceptado). **No acredita una caída real del
proveedor.**

## 1. Clasificación

### Origen de "tablero no encontrado"

- `connectors/monday.py`, en `get_board` y `get_board_metadata_only`: Monday
  responde correctamente, pero `boards` llega vacío para un id. Ocurre si el
  tablero se eliminó después del descubrimiento o si el token no tiene
  acceso.
- Antes era un `RuntimeError` genérico, que terminaba en 500 o en
  `tool_execution_error`.

### Tipificado en esta revisión

| Origen | Antes | Ahora | Estado de la fuente |
|---|---|---|---|
| Tablero vacío en `get_board` o `get_board_metadata_only` | `RuntimeError` | `MondayResourceNotFoundError` (`RuntimeError`) | `resource_not_found` |
| Ningún tablero declara el proyecto (`MondayService.get_project_metadata`) | `ValueError` | `MondayProjectNotFoundError` (también `ValueError`, conserva su contrato) | `resource_not_found` |
| HTTP 401 o 403 de Monday o Confluence | caída (`unavailable`) | credenciales o permisos | `invalid_configuration` |
| HTTP 404 de Monday o Confluence | caída | recurso inexistente | `resource_not_found` |
| HTTP 429, 5xx, timeout o conexión | caída | sin cambios | `unavailable` |

- **Error público del paso:** `source_resource_not_found`, no reintentable.
- **En la ejecución:** `_classify_step_error` usa el mismo tipo cuando el
  error es de configuración o de recurso. Las caídas conservan
  `external_service_error` o `timeout`, como antes.

### Deliberadamente sin tipificar

- **"El tablero no corresponde al proyecto solicitado"** (`ValueError` en
  `search_by_column_filters`): invariante de consistencia; el tablero se
  reasignó a otro dominio.
- **"No se encontró la página"** (`get_page_by_title`) y los adjuntos sin
  enlace (`download_attachment`): pertenecen a la ingesta de Confluence, no
  al flujo de consulta.
- **Errores GraphQL de Monday con HTTP 200:** siguen como fuente no
  disponible y no reintentable. Su contenido no se interpreta.

`classify_source_error` sigue reconociendo solo esos tipos. Las pruebas
comprueban que `ValueError`, `RuntimeError`, `KeyError` y `Exception`
genéricos no se capturan.

## 2. Propagación de la disponibilidad

| Consumidor | Qué recibe | Comprobado |
|---|---|---|
| Planner (prompt del catálogo) | El mismo `ProjectCatalog` de la petición | El prompt real enviado al LLM simulado contiene "FUENTES NO CONSULTABLES EN ESTA SOLICITUD: Monday" |
| Planner (metadata) | Subconjuntos `dict` solo para decidir qué tableros consultar; los fallos van a `metadata_errors` | Tablero eliminado → paso bloqueado con `source_resource_not_found` |
| Validador | El mismo objeto | Pasos bloqueados en todas las pruebas de fallo |
| Reanudación `/execute` | Un `ProjectCatalog` nuevo de esa petición | `/execute` con el transporte de Monday caído conserva el paso SQL |
| Copias | `copy.copy` y `copy.deepcopy` conservan `sources` | Probado |

- **Riesgo residual:** `dict(catalog)` y cualquier transformación a `dict`
  simple pierden `sources`, y un `dict` simple se interpreta como catálogo
  completo. El código actual no entrega catálogos transformados a esos
  consumidores, pero un cambio futuro podría hacerlo.
- **Hueco encontrado y corregido:** con la caída de Monday en el
  descubrimiento, el planner real lanzaba
  `ValueError: El plan requiere metadata Monday no disponible` (500) para un
  paso Monday.
  - La prueba anterior no lo detectó porque usaba un planner simulado.
  - Ahora, si Monday no pudo consultarse, un proyecto sin tablero detectado
    no cuenta como "metadata faltante", y el validador bloquea su paso con la
    causa correcta.

## 3. Tiempo de respuesta (documentado, sin optimizar)

**Aislar el error no aísla la latencia.** `get_catalog()` descubre
Confluence y Monday en paralelo y espera a ambos antes de planificar.

- **Una consulta solo SQL** no empieza hasta que termina el descubrimiento
  más lento, incluido el de una fuente que no necesita.
- **No hay caché:** cada petición vuelve a pagar ese tiempo mientras dura la
  caída.

Las cifras siguientes son **presupuestos por llamada y por intento**,
derivados de la configuración de los conectores. **No son un límite
absoluto** de la petición completa, que no está demostrado:

- el `timeout` de `requests` limita la conexión y cada espera entre bytes
  recibidos, no la duración total de una respuesta lenta;
- un descubrimiento puede hacer varias llamadas: paginación de tableros en
  Monday; espacio y búsqueda paginada en Confluence;
- después del catálogo vienen el planner y los pasos.

| Fuente | Política del conector | Presupuesto por llamada |
|---|---|---|
| Monday (una consulta GraphQL) | `MONDAY_TIMEOUT_SECONDS=30` por intento, `MONDAY_MAX_ATTEMPTS=3`, espera de 1 s y 2 s; reintenta timeout, conexión, 429 y 5xx | Con timeouts en los 3 intentos: 3 × 30 s de timeout + 1 s + 2 s de espera, unos **93 s** por llamada. Con errores de conexión rápidos, unos 3 s de espera más la duración de cada intento. |
| Confluence (una petición HTTP) | `CONFLUENCE_TIMEOUT_SECONDS=30` por petición, sin reintentos | Unos **30 s** por petición que agote el timeout. El primer fallo corta el descubrimiento, pero las peticiones anteriores lentas y correctas suman su propio tiempo. |

- **Comprobación:** `LatencyTests` mide el presupuesto sin esperar.
  - Monday: 3 intentos, cada uno con `timeout=30`, y esperas `[1.0, 2.0]`;
    suma 93 s.
  - Confluence: un intento con `timeout=30`.
  - Es una medida del presupuesto configurado por llamada, no del tiempo
    real de pared ni de un máximo de la petición.
- **Metadata en el planner:** los mismos reintentos aplican a
  `get_board_metadata`, pero solo cuando el plan tiene pasos Monday.

## 4. Prueba con inyección de fallos (`verificar_inyeccion_fallos.py`)

### Qué es real y qué está simulado

| Real (código del repositorio, sin sustituir) | Simulado (solo en el proceso de pruebas) |
|---|---|
| `connectors/monday.py` y `connectors/confluence.py`: construcción de la petición, timeouts, reintentos y clasificación | Transporte HTTP: `requests.post` (Monday) y `requests.Session.request` (Confluence) |
| `ProjectCatalogService` | Credenciales: constantes de módulo con valores ficticios. `.env` no se lee ni se modifica |
| `PlannerService.plan_with_metadata` (prompt, metadata, replanificación) | `time.sleep` del conector Monday (se registra, no duerme) |
| `PlanValidatorService`, `OrchestratorService`, `SynthesisService` | LLM del planner y de la síntesis |
| Rutas FastAPI `/api/query` y `/execute` (`TestClient`) | `SQLService` (texto a SQL y PostgreSQL), RAG (pgvector), estado de análisis e historial |

- **Red:** con `run_offline.py`, cualquier llamada que escapara a la red real
  se bloquea. Las URL simuladas usan el dominio `.invalid`.
- **Sin cambios externos:** no se modificaron red, credenciales ni servicios
  compartidos, y no hubo llamadas de pago.

### Pruebas (12)

- **Control:** sin fallos, el transporte simulado produce un catálogo
  completo coherente.
- **Comportamientos pedidos:**
  - SQL independiente continúa (Monday con timeout) y el prompt real del
    planner refleja la fuente caída;
  - una dependencia documental fallida (Confluence 503) bloquea el SQL
    dependiente: `source_unavailable` y `dependency_failed`, sin ejecutar RAG
    ni SQL;
  - una fuente caída (error de conexión de Monday) no se presenta como
    proyecto inexistente: `project_unverified`, no "No se encontró";
  - en una petición mixta (Monday 502), el paso SQL se conserva y Monday
    queda en "Información pendiente".
- **Clasificación:**
  - un tablero eliminado en la metadata bloquea solo su paso;
  - los estados 401, 403, 404, 429 y 503 se clasifican por causa;
  - los errores genéricos no se capturan.
- **Propagación:** las copias conservan el estado; `/execute` recibe el
  catálogo parcial.
- **Latencia:** presupuesto por llamada de Monday (3 intentos con timeout de
  30 s y esperas de 1 s y 2 s); Confluence con un solo intento.

### Resultados

- **Antes de esta revisión:** 6 de 12 pruebas fallan
  (`reproduccion_antes.txt`), con los archivos previos intercambiados
  temporalmente y restaurados con verificación byte a byte.
  - El 500 del planner real en dos pruebas.
  - El tablero eliminado y la tipificación.
  - Los estados 401, 403 y 404.
- **Después:** 12 de 12 (`resultado_despues.txt`).
- **Regresión completa:** 810 de 810, en la cadena y en todas las clases
  (`regresion.txt`).

## Archivos

Diff aislado de esta revisión: `REVISION_2.diff` (511 líneas, 6 archivos).

- `backend/app/connectors/monday.py`
- `backend/app/services/monday_service.py`
- `backend/app/services/project_catalog_service.py`
- `backend/app/services/planner_service.py`
- `backend/app/services/orchestrator_service.py`
- `verificar_inyeccion_fallos.py`: nueva hoja de la cadena.

## Limitaciones pendientes

- **Sin validación real.** Requiere una caída o un fallo controlado en un
  entorno real autorizado.
- **Latencia no aislada:** una consulta independiente espera al
  descubrimiento de las fuentes que no necesita. El presupuesto es de unos
  93 s por llamada GraphQL de Monday con timeouts y unos 30 s por petición de
  Confluence. No es un límite total demostrado. No se optimizó.
- **SQL, RAG y LLM simulados.** La prueba ejercita los conectores reales,
  pero no PostgreSQL ni pgvector.
- **Pendiente: conversión del catálogo a `dict`.** Convertir el
  `ProjectCatalog` en un `dict` simple pierde `sources`, y ese `dict` se
  interpreta como catálogo completo. El código actual no lo hace; es un riesgo
  para cambios futuros.
- **Pendiente: errores GraphQL con HTTP 200.** Se tratan como caída no
  reintentable; no se distingue recurso de permiso.
- **Limitación: búsqueda documental con Confluence caído.** Si falla el
  descubrimiento de Confluence, `rag_search` con dominio se bloquea aunque
  exista documentación indexada localmente en pgvector que podría
  responder. Es una decisión conservadora de la revisión 1: no se verifica la
  capacidad documental del proyecto sin el catálogo.
