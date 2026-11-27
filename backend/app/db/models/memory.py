from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base


class UserPreference(Base):
    """One explicit, user-owned preference (Phase 8 memory).

    Only values the user stated or confirmed are stored, never inferred ones, and each
    row records where it came from so the Memory page can show and delete it.
    """

    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint("source IN ('user', 'chat')", name="ck_user_preferences_source"),
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="user")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CartAction(Base):
    """A proposed cart change that only takes effect after explicit approval.

    The raw approval token is shown to the client once; only its SHA-256 is stored.
    A row moves ``pending`` -> ``committed`` | ``cancelled`` | ``expired`` and never
    back, which is what makes the token single-use.
    """

    __tablename__ = "cart_actions"
    __table_args__ = (
        CheckConstraint(
            "action IN ('add', 'remove', 'set_quantity', 'clear')", name="ck_cart_actions_action"
        ),
        CheckConstraint(
            "status IN ('pending', 'committed', 'cancelled', 'expired')",
            name="ck_cart_actions_status",
        ),
        Index("ix_cart_actions_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    parent_asin: Mapped[str | None] = mapped_column(
        ForeignKey("products.parent_asin", ondelete="CASCADE")
    )
    quantity: Mapped[int | None] = mapped_column(Integer)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    preview: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    result: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
