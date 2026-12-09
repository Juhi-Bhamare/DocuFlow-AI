"""Persist user preferences.

Revision ID: c72a9f483e16
Revises: b41f5c618294
"""
from alembic import op
import sqlalchemy as sa

revision = "c72a9f483e16"
down_revision = "b41f5c618294"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("SET LOCAL statement_timeout = '60s'"))
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("theme", sa.String(10), server_default=sa.text("'system'"), nullable=False),
        sa.Column("answer_language", sa.String(10), server_default=sa.text("'auto'"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_preferences")),
        sa.ForeignKeyConstraint(["user_id"], ["docuflow.users.id"], name=op.f("fk_user_preferences_user_id_users"), ondelete="CASCADE"),
        sa.CheckConstraint("theme IN ('system', 'light', 'dark')", name=op.f("ck_user_preferences_valid_theme")),
        sa.CheckConstraint("answer_language IN ('auto', 'en', 'hi', 'mr')", name=op.f("ck_user_preferences_valid_answer_language")),
        schema="docuflow"
    )


def downgrade():
    op.execute(sa.text("SET LOCAL lock_timeout = '5s'"))
    op.execute(sa.text("SET LOCAL statement_timeout = '60s'"))
    op.execute(sa.text("LOCK TABLE docuflow.user_preferences IN ACCESS EXCLUSIVE MODE"))
    op.execute(sa.text("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM docuflow.user_preferences) THEN
            RAISE EXCEPTION 'Downgrade blocked: saved account preferences exist.';
        END IF;
    END $$;"""))
    op.drop_table("user_preferences", schema="docuflow")
