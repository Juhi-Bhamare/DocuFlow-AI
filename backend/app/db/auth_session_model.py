# DOCUFLOW AI - AUTHENTICATION SESSION MODEL

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    false,
    func
)

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .user_model import User


# ==========================================
# 1. AUTHENTICATION SESSION MODEL
# ==========================================

class AuthSession(Base):

    __tablename__ = "auth_sessions"

    __table_args__ = (

        # Only lowercase SHA-256 hexadecimal
        # token hashes may be stored.

        CheckConstraint(
            "access_token_hash ~ '^[0-9a-f]{64}$'",
            name="access_token_hash_format"
        ),

        # Access tokens must expire after creation.

        CheckConstraint(
            "access_expires_at > created_at",
            name="access_expiration_after_creation"
        ),

        # Sessions must expire after creation.

        CheckConstraint(
            "expires_at > created_at",
            name="expiration_after_creation"
        ),

        # Access tokens cannot outlive their session.

        CheckConstraint(
            "access_expires_at <= expires_at",
            name="access_within_session"
        ),

        # Prevent invalid revocation timestamps.

        CheckConstraint(
            "revoked_at IS NULL "
            "OR revoked_at >= created_at",
            name="revocation_after_creation"
        ),

        # Enforce the maximum absolute session lifetime.

        CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '168 hours'",
            name="maximum_session_lifetime"
        ),

        # Standard sessions cannot exceed 24 hours.

        CheckConstraint(
            "remember_me OR expires_at <= "
            "created_at + INTERVAL '24 hours'",
            name="standard_session_lifetime"
        ),

        # Index account-specific session retrieval.

        Index(
            "ix_auth_sessions_user_id",
            "user_id"
        ),

        # Index expired session cleanup.

        Index(
            "ix_auth_sessions_expires_at",
            "expires_at"
        ),

    )

    # ======================================
    # 2. SESSION IDENTITY
    # ======================================

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    # ======================================
    # 3. ACCOUNT OWNERSHIP
    # ======================================

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "docuflow.users.id",
            ondelete="CASCADE"
        ),
        nullable=False
    )

    # ======================================
    # 4. ACCESS TOKEN PROTECTION
    # ======================================

    access_token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True
    )

    access_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    # ======================================
    # 5. ABSOLUTE SESSION EXPIRATION
    # ======================================

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    # ======================================
    # 6. SESSION REVOCATION
    # ======================================

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    # ======================================
    # 7. REMEMBER-ME PREFERENCE
    # ======================================

    remember_me: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false()
    )

    # ======================================
    # 8. SESSION CREATION TIMESTAMP
    # ======================================

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )


# ==========================================
# 9. AUTOMATED MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable


    class AuthSessionModelTests(unittest.TestCase):

        def setUp(self):

            self.table = AuthSession.__table__

            self.columns = self.table.columns

            self.check_constraints = {
                constraint.name: str(constraint.sqltext)
                for constraint in self.table.constraints
                if isinstance(
                    constraint,
                    CheckConstraint
                )
            }

        def test_table_name_and_schema(self):

            self.assertEqual(
                self.table.name,
                "auth_sessions"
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
                    "user_id",
                    "access_token_hash",
                    "access_expires_at",
                    "expires_at",
                    "revoked_at",
                    "remember_me",
                    "created_at"
                }
            )

        def test_uuid_primary_key(self):

            self.assertTrue(
                self.columns.id.primary_key
            )

            self.assertIsInstance(
                self.columns.id.type,
                Uuid
            )

            self.assertTrue(
                self.columns.id.type.as_uuid
            )

            self.assertIsNotNone(
                self.columns.id.default
            )

        def test_user_foreign_key(self):

            foreign_keys = list(
                self.columns.user_id.foreign_keys
            )

            self.assertEqual(
                len(foreign_keys),
                1
            )

            foreign_key = foreign_keys[0]

            self.assertEqual(
                foreign_key.target_fullname,
                "docuflow.users.id"
            )

            self.assertEqual(
                foreign_key.ondelete,
                "CASCADE"
            )

            self.assertIs(
                foreign_key.column,
                User.__table__.columns.id
            )

            self.assertFalse(
                self.columns.user_id.nullable
            )

        def test_access_token_hash_column(self):

            self.assertEqual(
                self.columns.access_token_hash.type.length,
                64
            )

            self.assertFalse(
                self.columns.access_token_hash.nullable
            )

        def test_access_token_hash_uniqueness(self):

            unique_columns = {
                tuple(constraint.columns.keys())
                for constraint in self.table.constraints
                if isinstance(
                    constraint,
                    UniqueConstraint
                )
            }

            self.assertEqual(
                unique_columns,
                {("access_token_hash",)}
            )

        def test_expected_check_constraints(self):

            expected_names = {
                "access_token_hash_format",
                "access_expiration_after_creation",
                "expiration_after_creation",
                "access_within_session",
                "revocation_after_creation",
                "maximum_session_lifetime",
                "standard_session_lifetime"
            }

            self.assertEqual(
                set(self.check_constraints),
                {
                    f"ck_auth_sessions_{name}"
                    for name in expected_names
                }
            )

        def test_hash_format_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_access_token_hash_format"
            ]

            self.assertIn(
                "^[0-9a-f]{64}$",
                constraint
            )

        def test_access_expiration_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_access_expiration_after_creation"
            ]

            self.assertIn(
                "access_expires_at > created_at",
                constraint
            )

        def test_session_expiration_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_expiration_after_creation"
            ]

            self.assertIn(
                "expires_at > created_at",
                constraint
            )

        def test_access_within_session_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_access_within_session"
            ]

            self.assertIn(
                "access_expires_at <= expires_at",
                constraint
            )

        def test_revocation_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_revocation_after_creation"
            ]

            self.assertIn(
                "revoked_at IS NULL",
                constraint
            )

            self.assertIn(
                "revoked_at >= created_at",
                constraint
            )

        def test_maximum_session_lifetime_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_maximum_session_lifetime"
            ]

            self.assertIn(
                "INTERVAL '168 hours'",
                constraint
            )

        def test_standard_session_lifetime_constraint(self):

            constraint = self.check_constraints[
                "ck_auth_sessions_standard_session_lifetime"
            ]

            self.assertIn(
                "remember_me OR",
                constraint
            )

            self.assertIn(
                "INTERVAL '24 hours'",
                constraint
            )

        def test_timezone_aware_timestamps(self):

            for field_name in (
                "created_at",
                "access_expires_at",
                "expires_at",
                "revoked_at"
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
                self.columns.access_expires_at.nullable
            )

            self.assertFalse(
                self.columns.expires_at.nullable
            )

            self.assertTrue(
                self.columns.revoked_at.nullable
            )

        def test_remember_me_defaults(self):

            column = self.columns.remember_me

            self.assertIsInstance(
                column.type,
                Boolean
            )

            self.assertFalse(column.nullable)

            self.assertIs(
                column.default.arg,
                False
            )

            self.assertEqual(
                str(column.server_default.arg).lower(),
                "false"
            )

        def test_expected_indexes(self):

            indexes = {
                index.name: tuple(index.columns.keys())
                for index in self.table.indexes
            }

            self.assertEqual(
                indexes,
                {
                    "ix_auth_sessions_user_id": ("user_id",),
                    "ix_auth_sessions_expires_at": ("expires_at",)
                }
            )

        def test_session_object_creation(self):

            now = datetime.now(timezone.utc)

            account_id = uuid4()

            session = AuthSession(
                user_id=account_id,
                access_token_hash="a" * 64,
                access_expires_at=now + timedelta(minutes=15),
                expires_at=now + timedelta(hours=24),
                created_at=now,
                remember_me=False
            )

            self.assertEqual(
                session.user_id,
                account_id
            )

            self.assertIsNone(
                session.revoked_at
            )

            self.assertFalse(
                session.remember_me
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.auth_sessions",
                ddl
            )

            self.assertIn(
                "PRIMARY KEY (id)",
                ddl
            )

            self.assertIn(
                "UNIQUE (access_token_hash)",
                ddl
            )

            self.assertIn(
                "REFERENCES docuflow.users (id)",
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

            self.assertIn(
                "BOOLEAN DEFAULT false NOT NULL",
                ddl
            )


    unittest.main(verbosity=2)