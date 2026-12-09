"""Document-scoped conversations and atomic question/answer turns."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base


class DocumentConversation(Base):
    __tablename__ = 'document_conversations'
    __table_args__ = (
        CheckConstraint("char_length(btrim(title)) BETWEEN 1 AND 120", name='valid_title'),
        CheckConstraint('turn_count BETWEEN 0 AND 100', name='valid_turn_count'),
        CheckConstraint('updated_at >= created_at', name='valid_timestamps'),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(ForeignKey('docuflow.documents.id', ondelete='CASCADE'), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    turn_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text('0'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ConversationTurn(Base):
    __tablename__ = 'conversation_turns'
    __table_args__ = (
        CheckConstraint('turn_number BETWEEN 1 AND 100', name='valid_turn_number'),
        CheckConstraint("char_length(btrim(question)) BETWEEN 1 AND 2000", name='valid_question'),
        CheckConstraint("char_length(btrim(answer)) BETWEEN 1 AND 6000", name='valid_answer'),
        CheckConstraint("status IN ('answered', 'insufficient')", name='valid_status'),
        CheckConstraint("CASE WHEN jsonb_typeof(sources) = 'array' THEN ((status = 'answered' AND jsonb_array_length(sources) BETWEEN 1 AND 6) OR (status = 'insufficient' AND jsonb_array_length(sources) = 0)) ELSE false END", name='valid_sources'),
    )
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('docuflow.document_conversations.id', ondelete='CASCADE'), primary_key=True)
    turn_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    sources: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
