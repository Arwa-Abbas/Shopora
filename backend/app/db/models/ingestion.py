from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.db.base import Base


class IngestionCheckpoint(Base):
    __tablename__ = "ingestion_checkpoints"

    stage: Mapped[str] = mapped_column(String(20), primary_key=True)
    source_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    source_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_mtime_ns: Mapped[int] = mapped_column(BigInteger, nullable=False)
    next_offset: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    line_number: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    stats: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
