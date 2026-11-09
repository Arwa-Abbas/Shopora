from sqlalchemy.dialects.postgresql import insert

from backend.app.db.models import Product, SystemMetadata
from backend.app.db.session import SessionLocal

SEED_ROWS = (
    {"key": "schema_stage", "value": "phase-4"},
    {"key": "catalog_source", "value": "Amazon Reviews 2023 / Amazon Fashion"},
)

DEMO_PRODUCTS = (
    {
        "parent_asin": "DEMO-SNEAKERS",
        "title": "Everyday sneakers",
        "main_category": "Fashion",
        "description": "Demo catalog item for local development.",
        "features": [],
        "categories": ["Shoes"],
        "details": {},
        "source": "demo",
    },
    {
        "parent_asin": "DEMO-JACKET",
        "title": "Lightweight jacket",
        "main_category": "Fashion",
        "description": "Demo catalog item for local development.",
        "features": [],
        "categories": ["Clothing"],
        "details": {},
        "source": "demo",
    },
    {
        "parent_asin": "DEMO-BAG",
        "title": "Everyday shoulder bag",
        "main_category": "Fashion",
        "description": "Demo catalog item for local development.",
        "features": [],
        "categories": ["Bags"],
        "details": {},
        "source": "demo",
    },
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
        session.execute(
            insert(Product)
            .values(DEMO_PRODUCTS)
            .on_conflict_do_nothing(index_elements=[Product.parent_asin])
        )


if __name__ == "__main__":
    seed_database()
    print("Shopora Phase 4 seed applied.")
