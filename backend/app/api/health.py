from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agentic.workflows.graph import run_bootstrap_graph
from backend.app.core.config import Settings, get_settings
from backend.app.db.session import get_db
from backend.app.schemas.health import ComponentHealth, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def api_health(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> HealthResponse:
    components: dict[str, ComponentHealth] = {}

    try:
        db.execute(text("SELECT 1"))
        vector_version = db.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar_one_or_none()
        detail = "PostgreSQL ready"
        if vector_version is not None:
            detail += f"; pgvector {vector_version}"
        components["database"] = ComponentHealth(status="ok", detail=detail)
    except SQLAlchemyError:
        components["database"] = ComponentHealth(
            status="error", detail="Database connection unavailable"
        )

    try:
        graph_result = run_bootstrap_graph()
        components["agentic"] = ComponentHealth(
            status="ok", detail=f"LangGraph {graph_result['status']}"
        )
    except Exception:  # pragma: no cover - defensive readiness boundary
        components["agentic"] = ComponentHealth(
            status="error", detail="LangGraph bootstrap failed"
        )

    overall = "ok" if all(item.status == "ok" for item in components.values()) else "degraded"
    return HealthResponse(
        status=overall,
        service=settings.app_name,
        environment=settings.app_env,
        components=components,
    )
