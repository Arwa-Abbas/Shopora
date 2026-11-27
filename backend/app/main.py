from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.auth import router as auth_router
from backend.app.api.cart import router as cart_router
from backend.app.api.catalog import router as catalog_router
from backend.app.api.chat import router as chat_router
from backend.app.api.health import router as health_router
from backend.app.api.memory import router as memory_router
from backend.app.api.missions import router as missions_router
from backend.app.api.saved import router as saved_router
from backend.app.core.config import get_settings

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Fail fast at startup on a malformed prompt file."""
    from agentic.prompts.loader import load_all

    load_all()
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Agentic fashion shopping assistant API",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health_router, prefix="/api")
app.include_router(catalog_router, prefix="/api")
app.include_router(chat_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(memory_router, prefix="/api")
app.include_router(cart_router, prefix="/api")
app.include_router(missions_router, prefix="/api")
app.include_router(saved_router, prefix="/api")


@app.get("/health", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}
