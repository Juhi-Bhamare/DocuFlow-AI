# DOCUFLOW AI - AUTHENTICATION REFRESH TOKEN MODEL

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text
)

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .auth_session_model import AuthSession


# ==========================================
# 1. REFRESH TOKEN MODEL
# ==========================================

class AuthRefreshToken(Base):

    __tablename__ = "auth_refresh_tokens"

    __table_args__ = (

        # Store only lowercase SHA-256 token hashes.

        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name="token_hash_format"
        ),

        # Tokens must expire after their creation.

        CheckConstraint(
            "expires_at > created_at",
            name="expiration_after_creation"
        ),

        # A refresh token cannot exceed seven days.

        CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '168 hours'",
            name="maximum_token_lifetime"
        ),

        # A token cannot be consumed before issuance.

        CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name="usage_after_creation"
        ),

        # Expired tokens cannot be marked as successfully used.

        CheckConstraint(
            "used_at IS NULL OR used_at < expires_at",
            name="usage_before_expiration"
        ),

        # Efficient session history retrieval.

        Index(
            "ix_auth_refresh_tokens_session_id",
            "session_id"
        ),

        # Efficient expired token cleanup.

        Index(
            "ix_auth_refresh_tokens_expires_at",
            "expires_at"
        ),

        # Permit only one unconsumed refresh token
        # per authentication session.
        #
        # Consumed tokens remain available for
        # replay detection.

        Index(
            "uq_auth_refresh_tokens_unconsumed_session",
            "session_id",
            unique=True,
            postgresql_where=text("used_at IS NULL")
        ),

    )

    # ======================================
    # 2. TOKEN RECORD IDENTITY
    # ======================================

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    # ======================================
    # 3. SESSION OWNERSHIP
    # ======================================

    session_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "docuflow.auth_sessions.id",
            ondelete="CASCADE"
        ),
        nullable=False
    )

    # ======================================
    # 4. TOKEN PROTECTION
    # ======================================

    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True
    )

    # ======================================
    # 5. TOKEN CREATION
    # ======================================

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    # ======================================
    # 6. TOKEN EXPIRATION
    # ======================================

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    # ======================================
    # 7. TOKEN CONSUMPTION
    # ======================================

    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )


# ==========================================
# 8. AUTOMATED MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable, CreateIndex


    class AuthRefreshTokenModelTests(unittest.TestCase):

        def setUp(self):

            self.table = AuthRefreshToken.__table__

            self.columns = self.table.columns

            self.constraints = {
                constraint.name: str(constraint.sqltext)
                for constraint in self.table.constraints
                if isinstance(constraint, CheckConstraint)
            }

            self.indexes = {
                index.name: index
                for index in self.table.indexes
            }

        def test_table_name_and_schema(self):

            self.assertEqual(
                self.table.name,
                "auth_refresh_tokens"
            )

            self.assertEqual(
                self.table.schema,
                "docuflow"
            )

        def test_expected_columns(self):

            self.assertEqual(
                set(self.columns.keys()),
                {
                    "id",
                    "session_id",
                    "token_hash",
                    "created_at",
                    "expires_at",
                    "used_at"
                }
            )

        def test_uuid_primary_key(self):

            column = self.columns.id

            self.assertTrue(column.primary_key)

            self.assertIsInstance(
                column.type,
                Uuid
            )

            self.assertTrue(column.type.as_uuid)

            self.assertIsNotNone(column.default)

        def test_session_foreign_key(self):

            foreign_keys = list(
                self.columns.session_id.foreign_keys
            )

            self.assertEqual(len(foreign_keys), 1)

            foreign_key = foreign_keys[0]

            self.assertEqual(
                foreign_key.target_fullname,
                "docuflow.auth_sessions.id"
            )

            self.assertEqual(
                foreign_key.ondelete,
                "CASCADE"
            )

            self.assertIs(
                foreign_key.column,
                AuthSession.__table__.columns.id
            )

            self.assertFalse(
                self.columns.session_id.nullable
            )

        def test_token_hash_column(self):

            self.assertEqual(
                self.columns.token_hash.type.length,
                64
            )

            self.assertFalse(
                self.columns.token_hash.nullable
            )

        def test_token_hash_uniqueness(self):

            unique_columns = {
                tuple(constraint.columns.keys())
                for constraint in self.table.constraints
                if isinstance(constraint, UniqueConstraint)
            }

            self.assertEqual(
                unique_columns,
                {("token_hash",)}
            )

        def test_expected_check_constraints(self):

            expected = {
                "token_hash_format",
                "expiration_after_creation",
                "maximum_token_lifetime",
                "usage_after_creation",
                "usage_before_expiration"
            }

            self.assertEqual(
                set(self.constraints),
                {
                    f"ck_auth_refresh_tokens_{name}"
                    for name in expected
                }
            )

        def test_token_hash_format_constraint(self):

            constraint = self.constraints[
                "ck_auth_refresh_tokens_token_hash_format"
            ]

            self.assertIn(
                "^[0-9a-f]{64}$",
                constraint
            )

        def test_expiration_after_creation(self):

            constraint = self.constraints[
                "ck_auth_refresh_tokens_expiration_after_creation"
            ]

            self.assertIn(
                "expires_at > created_at",
                constraint
            )

        def test_maximum_token_lifetime(self):

            constraint = self.constraints[
                "ck_auth_refresh_tokens_maximum_token_lifetime"
            ]

            self.assertIn(
                "INTERVAL '168 hours'",
                constraint
            )

        def test_usage_after_creation(self):

            constraint = self.constraints[
                "ck_auth_refresh_tokens_usage_after_creation"
            ]

            self.assertIn(
                "used_at IS NULL",
                constraint
            )

            self.assertIn(
                "used_at >= created_at",
                constraint
            )

        def test_usage_before_expiration(self):

            constraint = self.constraints[
                "ck_auth_refresh_tokens_usage_before_expiration"
            ]

            self.assertIn(
                "used_at IS NULL",
                constraint
            )

            self.assertIn(
                "used_at < expires_at",
                constraint
            )

        def test_timezone_aware_timestamps(self):

            for field_name in (
                "created_at",
                "expires_at",
                "used_at"
            ):

                with self.subTest(field=field_name):

                    column = self.columns[field_name]

                    self.assertIsInstance(
                        column.type,
                        DateTime
                    )

                    self.assertTrue(
                        column.type.timezone
                    )

        def test_timestamp_nullability(self):

            self.assertFalse(
                self.columns.created_at.nullable
            )

            self.assertFalse(
                self.columns.expires_at.nullable
            )

            self.assertTrue(
                self.columns.used_at.nullable
            )

        def test_creation_server_default(self):

            self.assertIsNotNone(
                self.columns.created_at.server_default
            )

        def test_expected_indexes(self):

            self.assertEqual(
                set(self.indexes),
                {
                    "ix_auth_refresh_tokens_session_id",
                    "ix_auth_refresh_tokens_expires_at",
                    "uq_auth_refresh_tokens_unconsumed_session"
                }
            )

            self.assertEqual(
                tuple(
                    self.indexes[
                        "ix_auth_refresh_tokens_session_id"
                    ].columns.keys()
                ),
                ("session_id",)
            )

            self.assertEqual(
                tuple(
                    self.indexes[
                        "ix_auth_refresh_tokens_expires_at"
                    ].columns.keys()
                ),
                ("expires_at",)
            )

        def test_single_unconsumed_token_index(self):

            index = self.indexes[
                "uq_auth_refresh_tokens_unconsumed_session"
            ]

            self.assertTrue(index.unique)

            self.assertEqual(
                tuple(index.columns.keys()),
                ("session_id",)
            )

            self.assertEqual(
                str(
                    index.dialect_options[
                        "postgresql"
                    ]["where"]
                ),
                "used_at IS NULL"
            )

        def test_postgresql_partial_index_definition(self):

            index = self.indexes[
                "uq_auth_refresh_tokens_unconsumed_session"
            ]

            ddl = str(
                CreateIndex(index).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE UNIQUE INDEX",
                ddl
            )

            self.assertIn(
                "WHERE used_at IS NULL",
                ddl
            )

        def test_new_token_object(self):

            now = datetime.now(timezone.utc)

            session_id = uuid4()

            token = AuthRefreshToken(
                session_id=session_id,
                token_hash="a" * 64,
                created_at=now,
                expires_at=now + timedelta(hours=24)
            )

            self.assertEqual(
                token.session_id,
                session_id
            )

            self.assertIsNone(token.used_at)

        def test_consumed_token_object(self):

            now = datetime.now(timezone.utc)

            token = AuthRefreshToken(
                session_id=uuid4(),
                token_hash="b" * 64,
                created_at=now,
                expires_at=now + timedelta(hours=24)
            )

            token.used_at = now + timedelta(minutes=15)

            self.assertIsNotNone(token.used_at)

            self.assertEqual(
                token.token_hash,
                "b" * 64
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.auth_refresh_tokens",
                ddl
            )

            self.assertIn(
                "PRIMARY KEY (id)",
                ddl
            )

            self.assertIn(
                "UNIQUE (token_hash)",
                ddl
            )

            self.assertIn(
                "REFERENCES docuflow.auth_sessions (id)",
                ddl
            )

            self.assertIn(
                "ON DELETE CASCADE",
                ddl
            )

            self.assertIn(
                "TIMESTAMP WITH TIME ZONE",
                ddl
            )

            for name in self.constraints:

                self.assertIn(name, ddl)


    unittest.main(verbosity=2)