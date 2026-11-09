from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.schemas.catalog import (
    CatalogFiltersResponse,
    CatalogPageResponse,
    CatalogSort,
    ProductDetailResponse,
    ReviewPageResponse,
    ReviewSort,
)
from backend.app.services.catalog import (
    CatalogSearch,
    get_catalog_filters,
    get_product,
    list_products,
    list_reviews,
    total_pages,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/products", response_model=CatalogPageResponse)
def catalog_products(
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(max_length=200)] = "",
    category: Annotated[str | None, Query(max_length=200)] = None,
    store: Annotated[str | None, Query(max_length=300)] = None,
    min_price: Annotated[float | None, Query(ge=0)] = None,
    max_price: Annotated[float | None, Query(ge=0)] = None,
    min_rating: Annotated[float | None, Query(ge=0, le=5)] = None,
    sort: CatalogSort = "relevance",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=60)] = 24,
) -> CatalogPageResponse:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=422, detail="min_price cannot exceed max_price")
    search = CatalogSearch(
        query=q.strip(),
        category=category,
        store=store,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    products, total = list_products(db, search)
    return CatalogPageResponse(
        items=products,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages(total, page_size),
        query=search.query,
        sort=sort,
    )


@router.get("/products/{parent_asin}", response_model=ProductDetailResponse)
def catalog_product(
    parent_asin: str, db: Annotated[Session, Depends(get_db)]
) -> ProductDetailResponse:
    product = get_product(db, parent_asin)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return ProductDetailResponse.model_validate(product)


@router.get("/products/{parent_asin}/reviews", response_model=ReviewPageResponse)
def catalog_product_reviews(
    parent_asin: str,
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=60)] = 20,
    sort: ReviewSort = "helpful",
) -> ReviewPageResponse:
    if get_product(db, parent_asin) is None:
        raise HTTPException(status_code=404, detail="Product not found")
    reviews, total = list_reviews(db, parent_asin, page, page_size, sort)
    return ReviewPageResponse(
        items=reviews,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages(total, page_size),
        sort=sort,
    )


@router.get("/filters", response_model=CatalogFiltersResponse)
def catalog_filters(db: Annotated[Session, Depends(get_db)]) -> CatalogFiltersResponse:
    return CatalogFiltersResponse.model_validate(get_catalog_filters(db))
