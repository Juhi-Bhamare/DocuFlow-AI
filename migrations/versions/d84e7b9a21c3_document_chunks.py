"""Persist page-aware document embeddings.
Revision ID: d84e7b9a21c3
Revises: c72a9f483e16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, REAL

revision = "d84e7b9a21c3"
down_revision = "c72a9f483e16"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("SET LOCAL statement_timeout = '60s'"))
    op.create_table(
        "document_chunks",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_digest", sa.String(64), nullable=False),
        sa.Column("model_digest", sa.String(64), nullable=False),
        sa.Column("embedding_model", sa.String(100), nullable=False),
        sa.Column("chunk_version", sa.Integer(), nullable=False),
        sa.Column("embedding", ARRAY(REAL()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("document_id", "chunk_index", name=op.f("pk_document_chunks")),
        sa.ForeignKeyConstraint(["document_id"], ["docuflow.documents.id"], ondelete="CASCADE", name=op.f("fk_document_chunks_document_id_documents")),
        sa.CheckConstraint("chunk_index >= 0 AND chunk_index < 512", name=op.f("ck_document_chunks_valid_chunk_index")),
        sa.CheckConstraint("page_number BETWEEN 1 AND 20", name=op.f("ck_document_chunks_valid_page_number")),
        sa.CheckConstraint("char_length(btrim(content)) BETWEEN 1 AND 1000", name=op.f("ck_document_chunks_valid_content")),
        sa.CheckConstraint("source_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_document_chunks_valid_source_digest")),
        sa.CheckConstraint("model_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_document_chunks_valid_model_digest")),
        sa.CheckConstraint("embedding_model = 'bge-m3:latest'", name=op.f("ck_document_chunks_valid_embedding_model")),
        sa.CheckConstraint("chunk_version = 1", name=op.f("ck_document_chunks_valid_chunk_version")),
        sa.CheckConstraint("array_ndims(embedding) = 1 AND cardinality(embedding) = 1024 AND array_position(embedding, NULL) IS NULL", name=op.f("ck_document_chunks_valid_embedding_dimensions")),
        schema="docuflow",
    )


def downgrade():
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("SET LOCAL statement_timeout = '60s'"))
    op.execute(sa.text("LOCK TABLE docuflow.document_chunks IN ACCESS EXCLUSIVE MODE"))
    op.execute(sa.text("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM docuflow.document_chunks) THEN
            RAISE EXCEPTION 'Downgrade blocked: document embeddings exist.';
        END IF;
    END $$;"""))
    op.drop_table("document_chunks", schema="docuflow")
