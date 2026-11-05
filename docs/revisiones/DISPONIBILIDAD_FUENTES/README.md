# Disponibilidad por fuente (E1)

Estado: corregido y probado localmente, con servicios simulados. **Sin
validación real:** provocar la caída de una fuente exigiría cambiar
credenciales o red, y eso no está autorizado.

## Reproducción (antes de editar)

Fichero: `reproduccion_antes.txt`. Con el código previo fallan 15 de 21
pruebas (2 fallos y 13 errores).

- **Consultas solo SQL:** HTTP 500 cuando falla el descubrimiento de Monday o
  de Confluence. `get_catalog()` propagaba la excepción desde
  `future.result()`.
- **Metadata de Monday en el planner:** el fallo terminaba en 500.
- **`/execute`:** el fallo terminaba en 500.
- **`GET /pending`:** el fallo terminaba en 500.
- **Proyecto que solo existe en Monday:** con Monday caído, el catálogo lo
  omitía y el validador habría respondido "no se encontró el proyecto".
- **Configuración inválida:** se mezclaba con una caída. La falta de token y
  los dominios duplicados eran `ValueError` o `RuntimeError` genéricos.

Las 6 pruebas que ya pasaban son guardas que deben seguir así:

- un error de programación se propaga;
- un proyecto inexistente con el catálogo completo sigue siendo
  `missing_capability`;
- un resultado vacío no es un fallo;
- una fuente sin proyectos no es una caída;
- un cambio real de tablero sigue siendo un 409;
- un error de programación en la metadata sigue dando 500.

## Dependencias reales de cada consulta

| Consulta | Necesita | Monday caído | Confluence caído |
|---|---|---|---|
| `sql_query` | `SCHEMA_REGISTRY` (estático) y PostgreSQL al ejecutar | Responde | Responde |
| `rag_search` con dominio | Índice local (pgvector) para buscar; **Confluence solo para verificar en el catálogo** que el proyecto tiene documentación | Responde | Bloqueada (`source_unavailable`) |
| `rag_search` sin dominio | Índice local | Responde | Responde |
| `monday_search` | Descubrimiento del tablero, metadata (filtros), API de Monday al ejecutar y reglas en PostgreSQL | Bloqueada | Responde |
| `sql_query` con dependencia documental | La regla de un paso `rag_search` previo | Responde | `dependency_failed`: no se ejecuta ni se inventa la regla |
| `GET /pending` y `/confirm` | Metadata actual de Monday | 503 tipado; la pendiente no cambia | — |
| `/execute` | Catálogo (revalidar el tablero), Monday y los demás pasos | El paso confirmado se bloquea; los demás se ejecutan | Los pasos documentales se bloquean |

**Decisión sobre `rag_search` con dominio:** la búsqueda no llama a
Confluence. Sin embargo, con Confluence caído no se puede verificar que el
proyecto tenga documentación, así que el paso se bloquea en lugar de usar el
índice sin esa verificación. Es una decisión conservadora y puede revisarse.

## Corrección

### Conectores

- Se añaden `MondayConfigurationError` (subclase de `ValueError`) y
  `ConfluenceConfigurationError` (subclase de `RuntimeError`).
- Cubren la falta de credenciales o de variables y el espacio inexistente.
- Al ser subclases, quien ya capturaba `ValueError` o `RuntimeError` mantiene
  su comportamiento.

### Catálogo (`project_catalog_service`)

- **Un catálogo por solicitud:** `get_catalog()` devuelve un `ProjectCatalog`
  (un `dict` con el atributo `sources`) creado en cada llamada.
- **Estado de cada fuente:**
  - `available`;
  - `unavailable`: `MondayExternalError` o `ConfluenceExternalError`, con su
    `retryable`;
  - `invalid_configuration`: los nuevos errores de configuración y
    `CatalogConfigurationError` para dominios duplicados.
- **Estado de cada proyecto por fuente:** `detected`, `not_detected`,
  `unavailable` o `invalid_configuration`. Una fuente fallida no acredita
  ausencia.
- **`classify_source_error`** es el único punto que reconoce los fallos
  esperados. Cualquier otra excepción se propaga, así que los errores de
  programación siguen dando 500.
- **`source_failure`** construye el error público del paso: `type`,
  `message`, `retryable`, `service` y `status_code`.

### Validador

Devuelve además `blocked`: pasos que necesitan una fuente no consultable.
Esos pasos no invalidan el plan, y el resto puede ejecutarse.

- **`source_unavailable` o `source_configuration_error`:** el paso necesita
  una fuente caída o mal configurada.
- **`project_unverified`:** el proyecto no aparece y el catálogo es parcial,
  así que no se afirma que no exista.
- **Con el catálogo completo, nada cambia:** `unknown_project` y
  `missing_capability` invalidan el plan como antes.

### Planner

- **Prompt del catálogo:**
  - una fuente fallida aparece como "no se pudo consultar en esta solicitud";
  - se añade una nota con la instrucción de planificar igualmente el paso y
    no usar `missing_capability` por esa causa;
  - la nota solo aparece cuando el catálogo es parcial; el prompt normal no
    cambia.
- **Metadata:** `plan_with_metadata(..., metadata_errors=dict)` registra por
  proyecto los fallos esperados de la metadata. Ese `dict` es propio de la
  solicitud. Sin él, el comportamiento es el anterior: el error se propaga.
- **Aclaración técnica:** si la aclaración necesita metadata que no llegó,
  lanza `MondayMetadataUnavailable`, que es un error tipado.

### Orquestador

- **`_blocked_steps`:** combina los pasos bloqueados por el validador y la
  metadata fallida.
- **En la ejecución:** los pasos bloqueados no se preparan para confirmación
  y fallan con su causa. Sus dependientes se omiten con `dependency_failed`
  (mecanismo existente).
- **Preparación del contexto Monday:** un fallo esperado bloquea el paso.
- **Mensajes:** "Información pendiente" muestra el mensaje de la fuente, y
  cada detalle parcial incluye `service`, un campo nuevo.
- **`MondayMetadataUnavailable`:** produce una respuesta `failed` controlada.

### Reanudación `/execute`

- Usa el mismo bloqueo.
- Un paso confirmado cuya fuente no puede consultarse no se ejecuta ni se
  revalida; los demás pasos sí se ejecutan.
- Un cambio real de tablero sigue siendo un 409.

### Rutas

- **`GET /pending`, `/confirm` y `/execute`:** un fallo esperado de una
  fuente da 503, con `detail` tipado (`type`, `service`, `retryable`). La
  solicitud pendiente no se modifica, así que puede reintentarse.
- **`/api/query`:** un fallo esperado de una fuente que no quedó acotado a un
  paso se devuelve como `failed` con su causa. Los demás errores siguen como
  antes.

### Concurrencia

La disponibilidad solo vive en objetos de la solicitud: el `ProjectCatalog`
de cada llamada y el `metadata_errors` local de `ask()`. No se guarda en
atributos de servicios compartidos.

No se introdujo caché ni datos históricos como sustituto.

## Archivos

- `backend/app/connectors/monday.py` y `backend/app/connectors/confluence.py`
- `backend/app/services/project_catalog_service.py`
- `backend/app/services/plan_validator_service.py`
- `backend/app/services/planner_service.py`
- `backend/app/services/orchestrator_service.py`
- `backend/app/api/monday_pending_confirmation.py` y `backend/app/api/query.py`
- `verificar_disponibilidad_fuentes.py`: nueva hoja de la cadena.
- `verificar_filtros_monday.py`: ajuste de una aserción, ver abajo.

Diff aislado: `DISPONIBILIDAD_FUENTES.diff` (1478 líneas, 10 archivos).

## Pruebas (21, servicios simulados)

Se usan el catálogo, el validador, el orquestador y las rutas reales. El
planner real se usa con un cliente LLM simulado. Los fallos se provocan con
excepciones en los conectores simulados.

- **Catálogo:**
  - Monday o Confluence caídos conservan las demás fuentes;
  - una configuración inválida, incluidos los dominios duplicados, no es una
    caída;
  - una fuente vacía está disponible;
  - los errores de programación se propagan;
  - el prompt no afirma ausencia.
- **Independientes:** SQL responde con Monday caído y con Confluence caído.
- **Bloqueadas:**
  - una regla documental con Confluence caído: el paso documental falla con
    `source_unavailable` y el SQL dependiente con `dependency_failed`, sin
    ejecutarse;
  - un proyecto que solo existe en la fuente caída da `project_unverified`,
    no "no se encontró";
  - un proyecto inexistente con el catálogo completo sigue siendo
    `missing_capability`;
  - una configuración inválida de Monday se informa como tal.
- **Mixta:** SQL responde y el paso de Monday queda pendiente, con
  `partial_tool_failure`, "Información pendiente" con la causa y
  `evidence_sufficient=false`.
- **Metadata y confirmación:**
  - un fallo de metadata en el planner bloquea solo el paso de Monday;
  - un error de programación en la metadata da 500;
  - `/execute` con Monday caído conserva el paso SQL y no ejecuta el de
    Monday;
  - un tablero cambiado sigue dando 409;
  - `GET /pending` con la metadata caída da 503 tipado.
- **Vacío frente a fallido:**
  - un tablero sin coincidencias es `success`;
  - una fuente sin proyectos es `missing_capability`, no una caída.
- **Concurrencia:** dos peticiones simultáneas. Una barrera fuerza el
  descubrimiento a la vez y solo una ve Monday caído. Cada respuesta
  corresponde a su propio catálogo, y el servicio no guarda estado.

**Ajuste de una prueba anterior:**
`verificar_filtros_monday.test_external_errors_are_not_hidden_as_filter_errors`
afirmaba un 500 como comportamiento conocido de E1, fuera de su alcance. Ahora
afirma `source_unavailable`, `service=monday` y `retryable=true`, sin
ejecutar ni crear confirmación. Conserva su propósito: un fallo externo no
se presenta como error de filtro.

**Resultados:**

- antes de la corrección: 15 de 21 fallan;
- después: 21 de 21 (`resultado_despues.txt`);
- regresión completa: 798 de 798, en la cadena y en todas las clases
  (`regresion.txt`).

## Límites

- **Sin validación real.** El criterio de cierre real de E1 queda pendiente.
- **Limitación: búsqueda documental con Confluence caído.** Si falla el
  descubrimiento de Confluence, `rag_search` con dominio se bloquea aunque
  exista documentación indexada localmente que podría responder. Es la
  decisión descrita arriba.
- **El planner puede declarar `missing_capability` por su cuenta** pese a la
  instrucción. En ese caso el mensaje lo redacta el modelo, no el backend;
  depende del LLM.
- **Aclaración técnica sin metadata:** toda la petición termina en `failed`,
  sin plan.
- **`/pending` y `/confirm` son operaciones completas:** con Monday caído
  responden 503, no parcial.
- **Fuera de E1:**
  - un fallo de PostgreSQL al leer las reglas semánticas de Monday o el
    historial;
  - la inconsistencia entre la metadata y el tablero del catálogo, que sigue
    siendo un `ValueError`.
- **Capturas por tipo:** un error externo no tipado de un conector (por
  ejemplo, un `RuntimeError` de "tablero no encontrado") no se clasifica como
  caída y sigue dando 500. Es deliberado: solo se capturan tipos esperados.
