"""The daily review, and the times posts are due."""
from datetime import datetime
import uuid

from sqlalchemy import DateTime, ForeignKey, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DailyBrief(Base):
    __tablename__ = "daily_briefs"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)          # New York date, YYYY-MM-DD
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    delivery: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)  # {"telegram": {...}, "email": {...}}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Slot(Base):
    """When a broadcast is due. Its state lives on the broadcast: scheduled, posted, vetoed."""
    __tablename__ = "slots"

    broadcast_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("broadcasts.id"), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    note: Mapped[str] = mapped_column(Text, nullable=True)                  # why it is held or was missed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
