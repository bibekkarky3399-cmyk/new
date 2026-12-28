import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.api.routes import router
from app.intelligence.routes import router as intelligence_router
from app.production.routes import router as production_router
from app.publishing.routes import router as publishing_router
from app.analytics.routes import router as analytics_router
from app.orchestrator.routes import router as orchestrator_router
from app.config import settings
from app.core.logging_config import configure_logging
from app.core.security import SecurityMiddleware
from app.database.session import initialize_database

configure_logging()
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    from app.core.job_queue import recover_stale_jobs
    recovered = recover_stale_jobs()
    if recovered:
        logger.warning("Re-queued %d interrupted background job(s).", recovered)
    logger.info("Application startup complete.")
    yield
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

@app.get("/")
def root():
    return {"app": settings.app_name, "version": settings.app_version, "docs": "/docs"}

app.include_router(router)
app.include_router(intelligence_router)
app.include_router(production_router)
app.include_router(publishing_router)
app.include_router(analytics_router)
app.include_router(orchestrator_router)
