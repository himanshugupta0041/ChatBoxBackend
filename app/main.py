from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import close_db, connect_db, get_db
from app.routes.chat import router as chat_router
from app.services.storage import ensure_upload_dirs


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    ensure_upload_dirs()
    await connect_db()
    try:
        await get_db().command("ping")
        app.state.db_ready = True
    except Exception as e:
        import logging
        logging.getLogger("uvicorn.error").exception("Database ping failed:")
        app.state.db_ready = False
    yield
    await close_db()


def create_app() -> FastAPI:
    settings = get_settings()
    ensure_upload_dirs()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(chat_router, prefix=settings.api_prefix)
    app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")

    @app.get("/health")
    async def health():
        db_ready = getattr(app.state, "db_ready", False)
        return {
            "status": "ok" if db_ready else "degraded",
            "service": settings.app_name,
            "mongodb": "connected" if db_ready else "unavailable",
        }

    @app.middleware("http")
    async def mongo_guard(request, call_next):
        if request.url.path.startswith("/api/"):
            if not getattr(app.state, "db_ready", False):
                raise HTTPException(
                    status_code=503,
                    detail="MongoDB is unavailable. Start MongoDB (docker compose up mongodb -d) or set MONGODB_URI.",
                )
        return await call_next(request)

    return app


app = create_app()
