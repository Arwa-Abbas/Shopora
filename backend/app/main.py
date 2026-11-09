from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.catalog import router as catalog_router
from backend.app.api.health import router as health_router
from backend.app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Agentic fashion shopping assistant API",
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


@app.get("/health", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}
