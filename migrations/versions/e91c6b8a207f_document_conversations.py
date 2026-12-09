"""Persist document conversations and complete answer turns.
Revision ID: e91c6b8a207f
Revises: d84e7b9a21c3
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision = 'e91c6b8a207f'
down_revision = 'd84e7b9a21c3'
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("SET LOCAL statement_timeout = '60s'"))
    op.create_table('document_conversations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('document_id', sa.Uuid(), nullable=False),
        sa.Column('title', sa.String(120), nullable=False),
        sa.Column('turn_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_document_conversations')),
        sa.ForeignKeyConstraint(['document_id'], ['docuflow.documents.id'], ondelete='CASCADE', name=op.f('fk_document_conversations_document_id_documents')),
        sa.CheckConstraint("char_length(btrim(title)) BETWEEN 1 AND 120", name=op.f('ck_document_conversations_valid_title')),
        sa.CheckConstraint('turn_count BETWEEN 0 AND 100', name=op.f('ck_document_conversations_valid_turn_count')),
        sa.CheckConstraint('updated_at >= created_at', name=op.f('ck_document_conversations_valid_timestamps')),
        schema='docuflow')
    op.create_index(op.f('ix_document_conversations_document_id'), 'document_conversations', ['document_id'], schema='docuflow')
    op.create_table('conversation_turns',
        sa.Column('conversation_id', sa.Uuid(), nullable=False),
        sa.Column('turn_number', sa.Integer(), nullable=False),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('sources', JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('conversation_id', 'turn_number', name=op.f('pk_conversation_turns')),
        sa.ForeignKeyConstraint(['conversation_id'], ['docuflow.document_conversations.id'], ondelete='CASCADE', name=op.f('fk_conversation_turns_conversation_id_document_conversations')),
        sa.CheckConstraint('turn_number BETWEEN 1 AND 100', name=op.f('ck_conversation_turns_valid_turn_number')),
        sa.CheckConstraint("char_length(btrim(question)) BETWEEN 1 AND 2000", name=op.f('ck_conversation_turns_valid_question')),
        sa.CheckConstraint("char_length(btrim(answer)) BETWEEN 1 AND 6000", name=op.f('ck_conversation_turns_valid_answer')),
        sa.CheckConstraint("status IN ('answered', 'insufficient')", name=op.f('ck_conversation_turns_valid_status')),
        sa.CheckConstraint("CASE WHEN jsonb_typeof(sources) = 'array' THEN ((status = 'answered' AND jsonb_array_length(sources) BETWEEN 1 AND 6) OR (status = 'insufficient' AND jsonb_array_length(sources) = 0)) ELSE false END", name=op.f('ck_conversation_turns_valid_sources')),
        schema='docuflow')


def downgrade():
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("LOCK TABLE docuflow.document_conversations, docuflow.conversation_turns IN ACCESS EXCLUSIVE MODE"))
    if op.get_bind().scalar(sa.text('SELECT EXISTS (SELECT 1 FROM docuflow.document_conversations)')):
        raise RuntimeError('Refusing to drop stored conversations.')
    op.drop_table('conversation_turns', schema='docuflow')
    op.drop_table('document_conversations', schema='docuflow')
