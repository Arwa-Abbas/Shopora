from dataclasses import dataclass
from math import ceil

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from backend.app.db.models import Product, Review
from backend.app.schemas.catalog import CatalogSort, ReviewSort


@dataclass(frozen=True)
class CatalogSearch:
    query: str = ""
    category: str | None = None
    store: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    min_rating: float | None = None
    sort: CatalogSort = "relevance"
    page: int = 1
    page_size: int = 24


def _apply_catalog_filters(statement: Select, search: CatalogSearch) -> Select:
    if search.query:
        tsquery = func.websearch_to_tsquery("english", search.query)
        statement = statement.where(Product.search_document.op("@@")(tsquery))
    if search.category:
        statement = statement.where(Product.main_category == search.category)
    if search.store:
        statement = statement.where(Product.store == search.store)
    if search.min_price is not None:
        statement = statement.where(Product.historical_price >= search.min_price)
    if search.max_price is not None:
        statement = statement.where(Product.historical_price <= search.max_price)
    if search.min_rating is not None:
        statement = statement.where(Product.average_rating >= search.min_rating)
    return statement


def build_catalog_statement(search: CatalogSearch) -> Select:
    statement = _apply_catalog_filters(select(Product), search)
    if search.sort == "relevance" and search.query:
        tsquery = func.websearch_to_tsquery("english", search.query)
        statement = statement.order_by(
            func.ts_rank_cd(Product.search_document, tsquery).desc(),
            Product.rating_number.desc().nullslast(),
            Product.parent_asin,
        )
    elif search.sort == "price_asc":
        statement = statement.order_by(
            Product.historical_price.asc().nullslast(), Product.parent_asin
        )
    elif search.sort == "price_desc":
        statement = statement.order_by(
            Product.historical_price.desc().nullslast(), Product.parent_asin
        )
    elif search.sort == "reviews":
        statement = statement.order_by(
            Product.rating_number.desc().nullslast(),
            Product.average_rating.desc().nullslast(),
            Product.parent_asin,
        )
    else:
        statement = statement.order_by(
            Product.average_rating.desc().nullslast(),
            Product.rating_number.desc().nullslast(),
            Product.parent_asin,
        )
    return (
        statement.options(selectinload(Product.images))
        .offset((search.page - 1) * search.page_size)
        .limit(search.page_size)
    )


def list_products(db: Session, search: CatalogSearch) -> tuple[list[Product], int]:
    count_statement = _apply_catalog_filters(select(func.count()).select_from(Product), search)
    total = db.execute(count_statement).scalar_one()
    products = db.scalars(build_catalog_statement(search)).unique().all()
    return list(products), total


def get_product(db: Session, parent_asin: str) -> Product | None:
    return (
        db.scalars(
            select(Product)
            .where(Product.parent_asin == parent_asin)
            .options(selectinload(Product.images))
        )
        .unique()
        .one_or_none()
    )


def list_reviews(
    db: Session,
    parent_asin: str,
    page: int,
    page_size: int,
    sort: ReviewSort,
) -> tuple[list[Review], int]:
    total = db.execute(
        select(func.count()).select_from(Review).where(Review.parent_asin == parent_asin)
    ).scalar_one()
    statement = select(Review).where(Review.parent_asin == parent_asin)
    if sort == "recent":
        statement = statement.order_by(Review.review_timestamp.desc().nullslast(), Review.id)
    elif sort == "rating":
        statement = statement.order_by(Review.rating.desc(), Review.helpful_vote.desc(), Review.id)
    else:
        statement = statement.order_by(
            Review.helpful_vote.desc(), Review.review_timestamp.desc().nullslast(), Review.id
        )
    reviews = db.scalars(statement.offset((page - 1) * page_size).limit(page_size)).all()
    return list(reviews), total


def get_catalog_filters(db: Session) -> dict:
    category_rows = db.execute(
        select(Product.main_category, func.count())
        .where(Product.main_category.is_not(None))
        .group_by(Product.main_category)
        .order_by(func.count().desc(), Product.main_category)
        .limit(50)
    ).all()
    store_rows = db.execute(
        select(Product.store, func.count())
        .where(Product.store.is_not(None))
        .group_by(Product.store)
        .order_by(func.count().desc(), Product.store)
        .limit(50)
    ).all()
    bounds = db.execute(
        select(
            func.min(Product.historical_price),
            func.max(Product.historical_price),
            func.min(Product.average_rating),
            func.max(Product.average_rating),
        )
    ).one()
    return {
        "categories": [{"value": value, "count": count} for value, count in category_rows],
        "stores": [{"value": value, "count": count} for value, count in store_rows],
        "price_min": bounds[0],
        "price_max": bounds[1],
        "rating_min": bounds[2],
        "rating_max": bounds[3],
    }


def total_pages(total: int, page_size: int) -> int:
    return ceil(total / page_size) if total else 0


def title_match_score(name: str, title: str) -> float:
    """Lexically match a shopper-named product to a catalog title."""
    wanted = " ".join(str(name or "").lower().split())
    actual = " ".join(str(title or "").lower().split())
    if not wanted or not actual:
        return 0.0
    if actual == wanted:
        return 1.0
    if wanted in actual:
        return 1.0
    wanted_tokens = [token.strip(".,;:-") for token in wanted.split() if len(token) >= 2]
    actual_tokens = set(actual.replace("-", " ").split())
    if not wanted_tokens:
        return 0.0
    hits = sum(1 for token in wanted_tokens if token in actual or token in actual_tokens)
    coverage = hits / len(wanted_tokens)
    return coverage if coverage == 1.0 else coverage * 0.5


def find_title_match(name: str, candidates: list[dict]) -> dict | None:
    """Return a candidate only when its title defensibly matches the name."""
    matches = [
        (title_match_score(name, str(candidate.get("title") or "")), candidate)
        for candidate in candidates
    ]
    matches = [(score, candidate) for score, candidate in matches if score >= 0.8]
    return max(matches, key=lambda item: item[0])[1] if matches else None
