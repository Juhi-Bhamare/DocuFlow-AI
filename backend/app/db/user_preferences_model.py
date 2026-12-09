"""Persist private account preferences independently of authentication."""
from datetime import datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base

class UserPreferences(Base):
    __tablename__ = "user_preferences"
    __table_args__ = (
        CheckConstraint("theme IN ('system', 'light', 'dark')", name="valid_theme"),
        CheckConstraint("answer_language IN ('auto', 'en', 'hi', 'mr')", name="valid_answer_language"),
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("docuflow.users.id", ondelete="CASCADE"), primary_key=True)
    theme: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'system'"))
    answer_language: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'auto'"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
