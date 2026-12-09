"""Page-scoped searchable text; ownership is inherited from the parent document."""
from datetime import datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import ARRAY, REAL
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base
from .document_model import Document


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        CheckConstraint("chunk_index >= 0 AND chunk_index < 512", name="valid_chunk_index"),
        CheckConstraint("page_number BETWEEN 1 AND 20", name="valid_page_number"),
        CheckConstraint("char_length(btrim(content)) BETWEEN 1 AND 1000", name="valid_content"),
        CheckConstraint("source_digest ~ '^[0-9a-f]{64}$'", name="valid_source_digest"),
        CheckConstraint("model_digest ~ '^[0-9a-f]{64}$'", name="valid_model_digest"),
        CheckConstraint("embedding_model = 'bge-m3:latest'", name="valid_embedding_model"),
        CheckConstraint("chunk_version = 1", name="valid_chunk_version"),
        CheckConstraint("array_ndims(embedding) = 1 AND cardinality(embedding) = 1024 AND array_position(embedding, NULL) IS NULL", name="valid_embedding_dimensions"),
    )
    document_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey(Document.__table__.c.id, ondelete="CASCADE"), primary_key=True)
    chunk_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    model_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(100), nullable=False)
    chunk_version: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(ARRAY(REAL()), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
