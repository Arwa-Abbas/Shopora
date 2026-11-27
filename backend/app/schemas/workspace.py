"""HTTP contracts for accounts, memory and the cart."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class RegisterRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str | None
    first_name: str | None = None
    last_name: str | None = None
    created_at: datetime | None = None


class LoginResponse(BaseModel):
    token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserResponse


class PreferenceValue(BaseModel):
    value: Any


class PreferenceItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    value: Any
    source: str
    updated_at: datetime


class MemoryResponse(BaseModel):
    allowed_keys: list[str]
    items: list[PreferenceItem]


CartActionName = Literal["add", "remove", "set_quantity", "clear"]


class CartActionRequest(BaseModel):
    action: CartActionName
    parent_asin: str | None = Field(default=None, max_length=32)
    quantity: int | None = None
    session_id: str | None = Field(default=None, max_length=36)


class CartActionResponse(BaseModel):
    action_id: str
    status: str
    preview: dict[str, Any]
    expires_at: datetime
    # Present only in the response that creates the action; it is never retrievable again.
    approval_token: str | None = None
    result: dict[str, Any] | None = None
    applied: bool | None = None


class ConfirmRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)


MissionStatus = Literal["draft", "active", "paused", "done"]


class MissionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    brief: str | None = Field(default=None, max_length=2000)
    status: MissionStatus = "draft"
    constraints: dict[str, Any] = Field(default_factory=dict)


class MissionUpdate(BaseModel):
    """Every field is optional; only the ones sent are changed."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    brief: str | None = Field(default=None, max_length=2000)
    status: MissionStatus | None = None
    constraints: dict[str, Any] | None = None


class MissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    brief: str | None
    status: str
    constraints: dict[str, Any]
    created_at: datetime


class SavedItemResponse(BaseModel):
    parent_asin: str
    title: str
    store: str | None
    main_category: str | None
    historical_price: float | None
    price_unknown: bool
    average_rating: float | None
    rating_number: int | None
    image_url: str | None
    saved_at: datetime
