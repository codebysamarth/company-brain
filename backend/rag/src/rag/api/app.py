from contextlib import asynccontextmanager
from pathlib import Path
import threading
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.rag.api.auth import PayloadSizeLimitMiddleware
from src.rag.api.connect import onboard_router, router as connect_router
from src.rag.api.ingestion import router as ingestion_router
from src.rag.api.search import router as search_router
from src.rag.api.visualizer import router as visualizer_router
from src.rag.api.webhooks import router as webhooks_router

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
TESTS_DIR = PROJECT_ROOT / "tests"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Background pre-warm for the embedding and reranker models so live search is instantaneous.

    Also creates the configured collection, so deletes and searches against a new, still-empty one do not 404.
    """
    def _warmup():
        try:
            from src.rag.services.embedding import EmbeddingService
            from src.rag.services.retrieval import Reranker
            from src.rag.services.vector_store import QdrantVectorStore
            QdrantVectorStore().init_collection()
            EmbeddingService().embed_texts(["warmup"])
            Reranker().model
        except Exception:
            pass

    threading.Thread(target=_warmup, daemon=True, name="model-warmup").start()
    yield


app = FastAPI(
    title="Enterprise RAG Data Ingestion Pipeline",
    description="High-throughput multimodal RAG ingestion, chunking, and vector indexing API.",
    version="1.0.0",
    lifespan=lifespan,
)

# 1. Enforce strict 50MB payload size limit middleware
app.add_middleware(PayloadSizeLimitMiddleware)

# 2. CORS middleware for internal service integration & browser access (including local files)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

# 3. Mount API routers
app.include_router(ingestion_router)
app.include_router(search_router)
app.include_router(webhooks_router)
app.include_router(visualizer_router)
app.include_router(connect_router)
app.include_router(onboard_router)

# 4. Static files and visualizer dashboard routes
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
@app.get("/pipeline-visualisation", include_in_schema=False)
@app.get("/visualizer", include_in_schema=False)
def get_pipeline_visualisation():
    """Serve the Pipeline Visualisation dashboard."""
    html_file = TESTS_DIR / "pipeline_visualisation.html"
    if not html_file.exists():
        html_file = STATIC_DIR / "pipeline_visualisation.html"
    if html_file.exists():
        return FileResponse(str(html_file), media_type="text/html")
    return {"message": "Pipeline Visualisation dashboard under construction", "endpoints": "/docs"}


@app.get("/health", tags=["Monitoring"])
def health_check() -> dict[str, str]:
    """Basic liveness and health probe."""
    return {"status": "healthy"}
