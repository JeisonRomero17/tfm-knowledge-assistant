from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.query import (
    router as query_router,
)

from backend.app.api.confluence_sync import (
    router as confluence_sync_router,
)

from backend.app.api.monday_metadata import (
    router as monday_metadata_router,
)

from backend.app.api.monday_pending_confirmation import (
    router as monday_pending_confirmation_router,
)

# Importar los servicios carga .env (load_dotenv), antes de comprobar la configuración de modelos.
from backend.app.services.orchestrator_service import (
    OrchestratorService,
)

from backend.app.core.llm_config import announce_configuration



@asynccontextmanager
async def lifespan(app: FastAPI):
    import time

    # Antes de cargar BGE-M3: una configuración incompleta no debe llegar a servir consultas.
    announce_configuration()

    print("Inicializando Orchestrator y modelo BGE-M3...")

    start = time.perf_counter()

    orchestrator = OrchestratorService()

    print(
        f"[STARTUP] Orchestrator inicializado en "
        f"{time.perf_counter() - start:.2f}s"
    )

    # Calentamiento del mismo modelo que utilizará el RAG.
    print("[STARTUP] Iniciando warm-up de BGE-M3...")

    warmup_start = time.perf_counter()

    embedding = (
        orchestrator.rag_service.embedding_service.embed_query(
            "Consulta de prueba para inicializar el modelo de embeddings."
        )
    )

    if len(embedding) != 1024:
        raise RuntimeError(
            f"Dimensión inesperada del embedding: {len(embedding)}"
        )

    print(
        f"[STARTUP] Warm-up completado en "
        f"{time.perf_counter() - warmup_start:.2f}s"
    )

    # Publicamos el Orchestrator solo después del calentamiento.
    app.state.orchestrator = orchestrator

    print(
        f"[STARTUP] Backend listo en "
        f"{time.perf_counter() - start:.2f}s"
    )

    yield

    print("Cerrando aplicación...")



app = FastAPI(
    title="NovaCorp Knowledge Assistant",
    description=(
        "API del prototipo de consulta unificada de "
        "conocimiento corporativo mediante IA generativa."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

app.include_router(query_router)
app.include_router(confluence_sync_router)
app.include_router(monday_metadata_router)
app.include_router(monday_pending_confirmation_router)

@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "novacorp-knowledge-assistant",
    }