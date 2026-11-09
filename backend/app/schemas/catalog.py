from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CatalogSort = Literal["relevance", "rating", "price_asc", "price_desc", "reviews"]
ReviewSort = Literal["helpful", "recent", "rating"]


class ProductImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    variant: str | None
    thumb_url: str | None
    large_url: str | None
    hi_res_url: str | None


class ProductSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    parent_asin: str
    title: str
    main_category: str | None
    store: str | None
    historical_price: float | None
    average_rating: float | None
    rating_number: int | None
    source: str
    images: list[ProductImageResponse]


class ProductDetailResponse(ProductSummaryResponse):
    description: str | None
    features: list
    categories: list
    details: dict
    updated_at: datetime


class CatalogPageResponse(BaseModel):
    items: list[ProductSummaryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    query: str
    sort: CatalogSort


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    asin: str | None
    rating: float
    title: str | None
    body: str | None
    review_timestamp: datetime | None
    helpful_vote: int
    verified_purchase: bool | None
    images: list


class ReviewPageResponse(BaseModel):
    items: list[ReviewResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    sort: ReviewSort


class FilterOptionResponse(BaseModel):
    value: str
    count: int = Field(ge=0)


class CatalogFiltersResponse(BaseModel):
    categories: list[FilterOptionResponse]
    stores: list[FilterOptionResponse]
    price_min: float | None
    price_max: float | None
    rating_min: float | None
    rating_max: float | None


class RetrievalItemResponse(BaseModel):
    product: ProductSummaryResponse
    score: float


class RetrievalResponse(BaseModel):
    query: str
    mode: Literal["lexical", "vector", "hybrid"]
    items: list[RetrievalItemResponse]
