import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from app.api.routes import router
from app.intelligence.routes import router as intelligence_router
from app.production.routes import router as production_router
from app.production.engine import clean_partials
from app.publishing.routes import router as publishing_router, sweep_interrupted
from app.analytics.routes import router as analytics_router
from app.orchestrator.routes import router as orchestrator_router
from app.ai.routes import router as ai_router
from app.content.routes import router as content_router
from app.system.routes import router as system_router
from app.studio.routes import router as studio_router
from app.compliance.routes import router as compliance_router
from app.content.growth import router as growth_router
from app.orchestrator.builder import router as automation_router
from app.production.studio_routes import router as create_router
from app.system.control import router as control_router
from app.config import PROJECT_ROOT, settings
from app.core.job_queue import PermanentError, RetryableError, recover_stale_jobs, worker
from app.core.logging_config import configure_logging
from app.core.security import SecurityMiddleware
from app.database.session import initialize_database
from app.system import automation

configure_logging()
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    recover_stale_jobs()
    sweep_interrupted()
    if removed := clean_partials():
        logger.info("Removed %s half-written media files from an earlier run.", removed)
    if settings.worker_enabled:
        worker.every_tick(automation.tick)
        worker.start()
    logger.info("Application startup complete.")
    yield
    worker.stop()
    logger.info("Application shutdown complete.")

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Local-first AI-assisted YouTube research and production workspace.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.add_middleware(SecurityMiddleware)

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "An unexpected server error occurred."})

@app.exception_handler(PermanentError)
async def permanent_error_handler(request: Request, exc: PermanentError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(RetryableError)
async def retryable_error_handler(request: Request, exc: RetryableError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(FileNotFoundError)
async def missing_file_handler(request: Request, exc: FileNotFoundError):
    logger.warning("Missing file on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=404, content={"detail": "The file was not found."})


for item in (router, intelligence_router, production_router, publishing_router, analytics_router, orchestrator_router, ai_router, content_router, system_router, studio_router, compliance_router, growth_router, automation_router, create_router, control_router):
    app.include_router(item)

# The built interface is served by this process, so everyday use needs one program and one port.
FRONTEND = PROJECT_ROOT / "frontend" / "dist"


@app.get("/", include_in_schema=False)
def root():
    if (FRONTEND / "index.html").is_file():
        return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})
    return {"app": settings.app_name, "version": settings.app_version, "docs": "/docs", "note": "The interface has not been built yet. Run scripts/install.ps1."}


if (FRONTEND / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")
