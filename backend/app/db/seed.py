from sqlalchemy.dialects.postgresql import insert

from backend.app.db.models import SystemMetadata
from backend.app.db.session import SessionLocal

SEED_ROWS = (
    {"key": "schema_stage", "value": "phase-1"},
    {"key": "catalog_source", "value": "Amazon Reviews 2023 / Amazon Fashion"},
)


def seed_database() -> None:
    """Insert deterministic bootstrap data; safe to run after every migration."""
    with SessionLocal.begin() as session:
        statement = insert(SystemMetadata).values(SEED_ROWS)
        statement = statement.on_conflict_do_update(
            index_elements=[SystemMetadata.key],
            set_={"value": statement.excluded.value},
        )
        session.execute(statement)


if __name__ == "__main__":
    seed_database()
    print("Shopora Phase 1 seed applied.")
