# Plataforma inteligente de consulta de conocimiento corporativo

Prototipo desarrollado como parte del Trabajo de Fin de Máster (TFM) de la Universidad Internacional de La Rioja (UNIR).

## Descripción

Plataforma de consulta de conocimiento corporativo basada en inteligencia artificial generativa, recuperación aumentada por generación (RAG) y conectores empresariales.

El sistema permite formular preguntas en lenguaje natural y consultar información procedente de diferentes fuentes, combinando recuperación documental, consultas a sistemas de gestión de proyectos y acceso controlado a bases de datos relacionales.

## Tecnologías

- **Backend:** Python y FastAPI.
- **Modelo de lenguaje:** OpenAI GPT-5.4-mini.
- **Embeddings:** BAAI/bge-m3.
- **Base de datos:** PostgreSQL 17 con pgvector.
- **Conectores:** Confluence y Monday.com.
- **Frontend previsto:** React.
- **Contenedores:** Docker Compose.

## Funcionalidades implementadas

- Interpretación de preguntas en lenguaje natural.
- Planificación y selección de fuentes de información.
- Recuperación semántica de documentación mediante RAG.
- Consulta de información de proyectos en Monday.com.
- Generación, validación y ejecución controlada de consultas SQL.
- Síntesis de respuestas a partir de múltiples fuentes.
- Trazabilidad de las fuentes utilizadas.
- API REST para consultar el asistente.

## Estructura del proyecto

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
│   ├── confluence/
│   └── monday/
├── frontend/
├── scripts/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## Requisitos

- Python y pip.
- Docker Desktop con Docker Compose.
- Acceso autorizado a OpenAI, Confluence y Monday.com para las funcionalidades que utilizan estos servicios.

## Instalación del backend

Desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Crear un archivo `.env` a partir de `.env.example` y configurar las variables de entorno correspondientes.

```powershell
Copy-Item .env.example .env
```

## Base de datos

Iniciar PostgreSQL y pgvector:

```powershell
docker compose up -d
```

Inicializar las estructuras necesarias:

```powershell
python -m scripts.init_vector_schema
python -m scripts.init_operational_schema
python -m scripts.init_sync_schema
```

Estos comandos están previstos para preparar los esquemas. Su ejecución completa en una base de datos nueva aún debe validarse.

Los datos operacionales simulados y la indexación documental requieren pasos adicionales de preparación. Los scripts de carga o reconstrucción pueden modificar datos existentes y deben revisarse antes de ejecutarse.

## Ejecución de la API

Desde la raíz del repositorio:

```powershell
python -m uvicorn backend.main:app --reload
```

La API estará disponible en:

- `http://127.0.0.1:8000`
- Documentación Swagger: `http://127.0.0.1:8000/docs`
- Estado del servicio: `http://127.0.0.1:8000/api/health`

El inicio de la API requiere las dependencias y configuraciones necesarias para los servicios utilizados por el orquestador.

## Endpoint de consulta

**POST** `/api/query`

Ejemplo de solicitud:

```json
{
  "question": "¿Cuál es el estado del proyecto Atlas?"
}
```

La respuesta se genera mediante el orquestador, que selecciona las fuentes pertinentes y procesa la información recuperada.

## Datos de prueba

El prototipo utiliza documentación y datos simulados para fines académicos.

Las exportaciones locales de Confluence y Monday.com no se incluyen en el repositorio por contener referencias específicas a los entornos utilizados durante las pruebas.

Para reproducir todas las funcionalidades se requiere preparar datos de ejemplo, configurar los conectores e indexar la documentación correspondiente.

## Estado del desarrollo

- Backend: prototipo funcional.
- Integración con PostgreSQL y pgvector: implementada.
- Integración con Confluence y Monday.com: implementada.
- Frontend React: pendiente de desarrollo.
- Reproducción completa desde un entorno limpio: pendiente de validación.

## Contexto académico

Este repositorio corresponde al desarrollo práctico del Trabajo de Fin de Máster de UNIR. Su finalidad es evaluar la viabilidad de una plataforma de consulta unificada de conocimiento corporativo mediante inteligencia artificial generativa, RAG y conectores empresariales.
