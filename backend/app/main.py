"""AMBROSE FastAPI Main Application Entrypoint.

Binds exclusively to 127.0.0.1 for local privacy and security.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_actions import router as actions_router
from app.api.routes_chat import router as chat_router
from app.api.routes_health import router as health_router
from app.api.routes_media import router as media_router
from app.api.routes_memory import router as memory_router
from app.api.routes_tasks import router as tasks_router
from app.api.routes_voice import router as voice_router
from app.core.config import get_settings
from app.core.personality import DEFAULT_GREETING, TAGLINE
from app.db.session import close_db, init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ambrose.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler for startup and shutdown routines."""
    settings = get_settings()
    logger.info("Initializing %s v%s...", settings.APP_NAME, settings.APP_VERSION)
    await init_db()
    logger.info("%s is online and ready on http://%s:%s", settings.APP_NAME, settings.HOST, settings.PORT)
    yield
    await close_db()
    logger.info("Shutting down %s...", settings.APP_NAME)


def create_app() -> FastAPI:
    """Factory creating and configuring the FastAPI instance."""
    settings = get_settings()

    app = FastAPI(
        title=f"{settings.APP_NAME} - {TAGLINE}",
        description="Core Personal AI Agent Backend inspired by JARVIS.",
        version=settings.APP_VERSION,
        lifespan=lifespan,
    )

    # CORS Middleware configuration
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.effective_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include Route Modules
    app.include_router(health_router)
    app.include_router(chat_router)
    app.include_router(voice_router)
    app.include_router(media_router)
    app.include_router(actions_router)
    app.include_router(memory_router)
    app.include_router(tasks_router)

    @app.get("/", tags=["Root"])
    async def root():
        """Root endpoint returning AMBROSE status and greeting."""
        return {
            "app": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "tagline": TAGLINE,
            "greeting": DEFAULT_GREETING,
            "status": "online",
        }

    @app.get("/api/ping", tags=["Health & Diagnostics"])
    async def ping():
        """Lightweight keep-alive endpoint with zero external API or DB calls."""
        return {
            "status": "ok",
            "app": settings.APP_NAME,
            "version": settings.APP_VERSION,
        }

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    # Explicitly bind to 127.0.0.1 per security requirements
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)
