# Plataforma inteligente de consulta de conocimiento corporativo

Prototipo desarrollado como parte del Trabajo de Fin de Máster (TFM) de la Universidad Internacional de La Rioja (UNIR).

## 1. Descripción

Plataforma de consulta de conocimiento corporativo basada en inteligencia artificial generativa, recuperación aumentada por generación (RAG) y conectores empresariales. Permite formular preguntas en lenguaje natural, recuperar documentación de Confluence, consultar información de proyectos de Monday.com y generar consultas SQL controladas sobre datos relacionales simulados en PostgreSQL. La respuesta presenta las fuentes utilizadas cuando existe evidencia recuperada.

Este repositorio es un **prototipo académico local**, no una aplicación preparada para exposición pública.

## 2. Tecnologías y funcionalidades

- **Backend:** Python, FastAPI.
- **Frontend:** React (servidor de desarrollo Vite).
- **Modelos de lenguaje:** OpenAI `gpt-5.4-mini` por defecto; la configuración validada usa además `gpt-6.1-sol` en cuatro etapas (sección 5.1). Requiere acceso autorizado a la API.
- **Embeddings:** `BAAI/bge-m3` (1024 dimensiones).
- **Base de datos:** PostgreSQL 17 con extensión `pgvector`.
- **Fuentes externas:** Confluence y Monday.com.
- **Contenedores:** Docker Compose para PostgreSQL.

Funcionalidades implementadas: planificación de consultas, búsqueda semántica RAG, integración con Monday.com, generación y validación de SQL de solo lectura, síntesis de respuestas con fuentes, y sincronización incremental de páginas de Confluence mediante API. La eliminación automática de páginas ausentes está deshabilitada por defecto como medida de seguridad.

## 3. Estructura principal

```text
prototype/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── connectors/
│   │   ├── core/
│   │   ├── models/
│   │   ├── repositories/
│   │   └── services/
│   └── main.py
├── data/
├── frontend/
├── scripts/
├── .env.example
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## 4. Requisitos previos

- Windows con PowerShell (los comandos siguientes están escritos para este entorno).
- Python y `pip`, en una versión compatible con `requirements.txt`.
- Node.js y npm compatibles con el proyecto React/Vite.
- Docker Desktop con Docker Compose habilitado.
- Conexión a Internet para instalar dependencias y descargar inicialmente el modelo BGE-M3.
- Credenciales y permisos propios para OpenAI, Confluence y Monday.com si se desea utilizar esas integraciones.

**Importante:** el repositorio no proporciona cuentas ni credenciales de los servicios externos. Las exportaciones de datos externos utilizadas durante el desarrollo no se distribuyen automáticamente con el código.

## 5. Preparación de variables de entorno

Desde la raíz `prototype/`:

```powershell
Copy-Item .env.example .env
```

Editar `.env` y configurar los valores correspondientes:

```dotenv
# OpenAI
OPENAI_API_KEY=

# Confluence
CONFLUENCE_BASE_URL=
CONFLUENCE_EMAIL=
CONFLUENCE_API_TOKEN=
CONFLUENCE_SPACE_KEY=

# Monday.com
MONDAY_API_TOKEN=

# PostgreSQL local (Docker Compose)
POSTGRES_HOST=localhost
POSTGRES_PORT=5433
POSTGRES_DB=tfm_prototype
POSTGRES_USER=tfm_user
POSTGRES_PASSWORD=
```

`POSTGRES_PASSWORD` debe tener un valor no vacío antes de iniciar Docker. La contraseña configurada en `.env` se usa para crear el usuario de PostgreSQL **cuando se inicializa un volumen nuevo**. Cambiarla posteriormente en `.env` no modifica por sí solo la contraseña de una base ya existente.

No subir `.env`, claves de API ni contraseñas al repositorio. Mantener `.env.example` únicamente como plantilla.

### 5.1. Modelos validados

El código usa `gpt-5.4-mini` por defecto. **La configuración validada** ejecuta cuatro etapas con `gpt-6.1-sol` y esfuerzo `medium`, mediante estas variables:

```dotenv
DOCUMENTARY_EXTRACTION_MODEL=gpt-6.1-sol
DOCUMENTARY_EXTRACTION_EFFORT=medium
DOCUMENTARY_CHECK_MODEL=gpt-6.1-sol
DOCUMENTARY_CHECK_EFFORT=medium
SQL_GENERATION_MODEL=gpt-6.1-sol
SQL_GENERATION_EFFORT=medium
SYNTHESIS_MODEL=gpt-6.1-sol
SYNTHESIS_EFFORT=medium
```

| Etapa | Modelo validado |
|---|---|
| Extracción de reglas, comprobación por regla, generación y reparación de SQL, síntesis y su corrección | `gpt-6.1-sol`, esfuerzo `medium` (configurable) |
| Planificador, intérprete del estado, revisión de predicados, plan de salida, revisiones de criterios y de operación | `gpt-5.4-mini` (fijo) |

- **Sin estas variables** todas las etapas usan `gpt-5.4-mini`. Esa configuración **no** es la validada, y la extracción guardaría reglas aparte, porque la caché de reglas incluye el modelo.
- **Dónde definirlas:** en `.env` o en la consola del backend; la variable de la consola tiene prioridad. `.env.example` las documenta. Las validaciones se hicieron con las variables en la consola. `verificar_arranque.py` solo mira las de la consola, salvo con `--cargar-env .env`.
- **Perfil:** `LLM_PROFILE` declara la intención: `default` (sin variables), `validated` (las 8 validadas) o `custom` (cada etapa definida o predeterminada a propósito). Sin perfil, ninguna variable equivale a `default` y las 8 validadas a `validated`.
- **Arranque:** antes de cargar BGE-M3, el log publica `[LLM CONFIG]` con la configuración efectiva. Una combinación parcial, contradictoria o con un esfuerzo no válido detiene el arranque.
- **Producción no fija `max_output_tokens`** y usa los reintentos por defecto del SDK.

## 6. Instalación del backend

Ejecutar desde `prototype/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Si PowerShell bloquea la activación, revisar la política de ejecución del entorno o utilizar directamente el intérprete de `.venv`; no es necesario modificar la política del sistema para todo el equipo.

## 7. Base de datos: instalación inicial

### 7.1. Iniciar PostgreSQL

El archivo `docker-compose.yml` utiliza `pgvector/pgvector:pg17`, publica PostgreSQL solo en `127.0.0.1:5433` y mantiene sus datos en el volumen persistente `tfm_postgres_data`.

```powershell
docker compose up -d
docker compose ps
```

Esperar a que PostgreSQL esté listo. Si es necesario, revisar:

```powershell
docker compose logs postgres
```

**Nota:** `docker compose up -d` crea/inicia el servidor, pero **no** crea automáticamente todas las tablas de la aplicación ni inserta los datos académicos.

### 7.2. Crear extensión, tablas e índices

Desde `prototype/`, con el entorno virtual activo y `.env` configurado:

```powershell
python -m scripts.init_vector_schema
python -m scripts.init_operational_schema
python -m scripts.init_sync_schema
python -m scripts.create_conversation_turns_table
python -m scripts.create_monday_semantics_table
python -m scripts.create_monday_pending_queries_table
python -m scripts.create_documentary_rules_tables
```

Estos scripts preparan:

- Extensión `vector`, tabla `public.knowledge_chunks` con embeddings `VECTOR(1024)`, metadatos, dominio e índice por dominio.
- Esquemas y tablas operacionales de los proyectos simulados Atlas, Boreal y Cobalto, incluidas sus relaciones.
- Tabla `confluence_sync_pages` para registrar versiones y estados de sincronización documental.
- Tabla `assistant_config.conversation_turns` (historial conversacional) con su índice de lectura. El script es idempotente.
  - Si la tabla ya existe, comprueba que sea compatible con el servicio y, como mucho, añade el índice que falte.
  - Si la tabla es incompatible, informa del problema y termina con código 2 sin modificar nada.
  - Comprobación: `SELECT to_regclass('assistant_config.conversation_turns');` no debe devolver `NULL`.
- Tablas `assistant_config.monday_board_semantics` y `assistant_config.monday_pending_queries`, que necesita el flujo de consulta. Hay que crearlas en ese orden: la primera crea el esquema.
- Tablas `assistant_config.confluence_page_structure` y `assistant_config.documentary_rules` (reglas documentales automáticas). El script es idempotente; si una tabla es incompatible, informa y termina con código 2 sin modificar nada. **Deben existir antes de sincronizar:** la sincronización guarda la estructura junto con los fragmentos.

No es necesario ejecutar manualmente en pgAdmin las sentencias `CREATE EXTENSION`, `CREATE TABLE` y `ALTER TABLE` utilizadas durante el desarrollo: están incorporadas en los scripts de inicialización.

### 7.3. Cargar y verificar los datos operacionales simulados

**Solo durante la preparación inicial de una base de demostración o cuando se desee restablecer deliberadamente esos datos:**

```powershell
python -m scripts.seed_operational_data
python -m scripts.test_operational_data
```

`seed_operational_data.py` puede eliminar o reemplazar registros operacionales previos. **No ejecutarlo contra una base con datos que se necesiten conservar.** La validación comprueba las cantidades y reglas previstas por el conjunto de datos simulado.

### 7.4. Persistencia y precauciones

El volumen Docker conserva los datos entre reinicios. **No ejecutar `docker compose down -v`** sobre el entorno habitual, porque elimina el volumen de PostgreSQL y sus datos. Para pruebas de instalación limpia, usar un proyecto/volumen Docker separado o una base de datos de prueba.

## 8. Índice documental de Confluence (RAG)

La tabla `knowledge_chunks` comienza vacía al crear una base desde cero. Para que el asistente responda preguntas documentales, es necesario poblar el índice con contenido accesible de Confluence.

### 8.1. Sincronización inicial o incremental

1. Configurar `CONFLUENCE_BASE_URL`, `CONFLUENCE_EMAIL`, `CONFLUENCE_API_TOKEN` y `CONFLUENCE_SPACE_KEY` en `.env`.
2. Crear las tablas indicadas en la sección 7.
3. Levantar la API (sección 10).
4. Invocar `POST /api/confluence/sync` desde Swagger o PowerShell.

```powershell
Invoke-RestMethod `
    -Uri "http://127.0.0.1:8000/api/confluence/sync" `
    -Method POST | ConvertTo-Json -Depth 6
```

En una base vacía, las páginas detectadas como nuevas se procesarán y se generarán sus chunks y embeddings, y se guardará la estructura de cada página. En sincronizaciones posteriores, las páginas sin cambios no deberían reindexarse y las modificadas se actualizarán selectivamente. El procesamiento puede tardar varios minutos y consumir recursos de CPU/memoria; no lanzar peticiones simultáneas.

**Seguridad:** el endpoint actual invoca `sync(allow_deletions=False)`; no elimina automáticamente las páginas que hayan dejado de aparecer en el listado remoto. El endpoint está destinado a pruebas locales y todavía no incorpora autenticación ni control de concurrencia para despliegue público.

### 8.2. Reglas documentales

Las preguntas que aplican una regla documental a datos (por ejemplo, un SLA) se comprueban regla por regla. Las reglas se extraen automáticamente de la estructura de las páginas de Confluence, sin listas manuales, y se guardan por página, versión, hash, contrato y modelo. La primera consulta sobre una página las extrae y paga esa llamada; las siguientes las reutilizan.

Si la base ya tenía páginas sincronizadas antes de estas tablas, guardar su estructura no requiere reindexar:

```powershell
python -m scripts.backfill_page_structure            # informe, sin escribir
python -m scripts.backfill_page_structure --aplicar
```

Sin estructura de la versión de la evidencia, la consulta falla de forma controlada; nunca acepta sin comprobar.

### 8.3. Scripts de indexación antiguos

Los scripts `index_confluence.py`, `chunk_confluence.py` y `embed_confluence.py` pertenecen al flujo de indexación completa. **No utilizar `embed_confluence.py` como actualización incremental sobre una base existente:** su procedimiento elimina previamente los chunks de la fuente Confluence antes de reconstruirlos.

`bootstrap_confluence_sync_state.py` está destinado a registrar en `confluence_sync_pages` páginas **ya indexadas** durante una migración. No es necesario para una instalación nueva que utilice directamente la sincronización incremental.

### 8.4. Limitación de reproducibilidad documental

La documentación de Confluence no se crea con Docker Compose ni con los scripts SQL. El evaluador necesitará acceso a un espacio autorizado con contenido de demostración o un conjunto documental alternativo preparado expresamente para evaluación. **No se garantiza obtener exactamente las mismas respuestas documentales sin las mismas fuentes e índice.**

## 9. Monday.com

Configurar `MONDAY_API_TOKEN` con acceso a los tableros autorizados. La conexión consulta datos del servicio externo: iniciar PostgreSQL y cargar datos operacionales **no** crea automáticamente los tableros de Monday.com.

Existen scripts de exportación/importación y migración de tableros en `scripts/`, pero pueden crear o modificar recursos remotos. Su uso debe revisarse antes de ejecutarlos; **no forman parte de la instalación automática recomendada**. La reproducción integral de las consultas de Monday requiere disponer de tableros de prueba adecuados.

## 10. Ejecutar FastAPI

Desde `prototype/`, con `.venv` activado:

```powershell
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Direcciones locales:

- API: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Salud: http://127.0.0.1:8000/api/health

Endpoints principales:

| Método | Ruta                   | Propósito                         |
| ------ | ---------------------- | --------------------------------- |
| `GET`  | `/api/health`          | Verificar que la API responde     |
| `POST` | `/api/query`           | Consultar al asistente            |
| `POST` | `/api/confluence/sync` | Sincronizar páginas de Confluence |

Ejemplo de consulta desde Swagger (`POST /api/query`):

```json
{
  "question": "¿Cuál es el estado del proyecto Atlas?"
}
```

La disponibilidad de una respuesta depende de las credenciales configuradas, de los datos de demostración y de las fuentes accesibles.

## 11. Ejecutar el frontend React

Abrir **otra terminal** desde `prototype/`:

```powershell
cd frontend
npm install
npm run dev
```

Abrir la dirección local que indique Vite (habitualmente `http://localhost:5173`). Mantener FastAPI ejecutándose en la otra terminal. Si el frontend tiene una URL de API configurable, comprobar que apunte al backend local en el puerto `8000`.

## 12. Comprobaciones recomendadas

Después de la instalación:

1. Confirmar que `docker compose ps` muestra PostgreSQL en ejecución.
2. Ejecutar `python -m scripts.test_operational_data` sobre la base de demostración.
3. Abrir `http://127.0.0.1:8000/api/health` y `http://127.0.0.1:8000/docs`.
4. Comprobar que el frontend carga y se comunica con `/api/query`.
5. Para RAG, comprobar que Confluence se ha sincronizado y que la consulta devuelve evidencia documental.
6. Para Monday.com, verificar que el token permite acceder a los tableros de demostración.

Pruebas automatizadas específicas disponibles en el repositorio:

```powershell
python -m scripts.test_confluence_sync_unchanged
python -m scripts.test_confluence_sync_updated
python -m scripts.test_confluence_sync_transaction
python -m scripts.test_confluence_sync_api
```

Estas pruebas utilizan simulaciones para ciertos componentes y **no sustituyen** una prueba completa de instalación desde cero. Algunas pruebas pueden inicializar el modelo local BGE-M3.

## 13. Problemas conocidos y limitaciones

- **Planificación de documentación general:** algunas preguntas sobre páginas de Confluence sin proyecto explícito pueden recibir `missing_capability`; pendiente de corregir la selección obligatoria de dominio.
- **Enlaces de fuentes:** algunos enlaces «Abrir fuente» pueden devolver `Not Found`; pendiente de revisar las URL almacenadas y su presentación.
- **Rendimiento:** la sincronización de páginas con adjuntos y contenido enriquecido puede tardar varios minutos; pendiente de optimizar la reutilización/carga del modelo de embeddings.
- **Sincronización:** las eliminaciones automáticas permanecen deshabilitadas; falta verificación segura de páginas ausentes.
- **Seguridad:** el endpoint de sincronización no debe exponerse públicamente sin autenticación, autorización y control de concurrencia.
- **Reproducibilidad:** la secuencia completa en una base y equipo limpios aún no ha sido validada de extremo a extremo.
- **Consultas temporales:** la sesión SQL se fija en UTC y «hoy» es el día UTC de la transacción, que la respuesta muestra en «Criterios aplicados» si la consulta usa una forma reconocida de día actual. Solo `created_at` y `closed_at` de los casos de Cobalto tienen zona documentada (UTC); en las demás columnas sin zona no se asume ninguna, y la respuesta explica cómo se compararon y que el resultado puede desplazarse. Si el usuario pide otra zona, la consulta puede aplicarla y la respuesta la muestra, sin que el backend verifique que sea la pedida.
- **Atribución de valores:** la síntesis bloquea dos contradicciones comprobables entre un valor o una etiqueta y su fila. Lo que no puede leer no se valida; la exactitud de una respuesta debe contrastarse con una referencia independiente.
- **Latencia:** una pregunta con regla documental tarda ≈ 80-90 s en lo medido y puede llegar a ≈ 180 s si necesita una reparación. Casi la mitad es la comprobación por regla.
- **Variabilidad:** los casos se validaron pocas veces. El modelo puede pedir una aclaración en un seguimiento, o rechazar un SQL correcto de una forma no acreditada, en cuyo caso el paso falla de forma controlada.
- **Sincronización de una página modificada:** probada con reglas en una base aislada, no con un cambio real en Confluence.

## 14. Alcance académico

Los datos operacionales son simulados. Las fuentes Confluence y Monday.com requieren entornos externos autorizados. Las pruebas del prototipo evalúan el diseño, la recuperación de información, la consulta de datos y la sincronización incremental en un entorno local controlado. No se deben utilizar datos empresariales confidenciales en el material entregado.

## 15. Estado del desarrollo

- Backend FastAPI y orquestación: funcionales en entorno local.
- Frontend React: implementado y utilizado en pruebas funcionales.
- PostgreSQL y pgvector: integrados; esquema y datos operacionales inicializables mediante scripts.
- Confluence: consulta RAG y sincronización incremental implementadas y probadas localmente con una actualización de página.
- Reglas documentales automáticas: implementadas; validadas por `POST /api/query` con la configuración de la sección 5.1 (registro y límites en `docs/revisiones/ETIQUETAS_SALIDA/revision_18/CIERRE.md`).
- Monday.com: conector implementado; requiere acceso externo para reproducir consultas.
- Instalación completa en entorno limpio: **pendiente de validación**.
