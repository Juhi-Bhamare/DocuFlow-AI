# DOCUFLOW AI - PASSWORD RESET CREDENTIAL MODEL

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
from .user_model import User
from .otp_challenge_model import OTPChallenge


# ==========================================
# 1. PASSWORD RESET CREDENTIAL MODEL
# ==========================================

class PasswordResetCredential(Base):

    __tablename__ = "password_reset_credentials"

    __table_args__ = (

        # Store only protected SHA-256 token hashes.

        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name="token_hash_format"
        ),

        # Credential expiration must follow creation.

        CheckConstraint(
            "expires_at > created_at",
            name="expiration_after_creation"
        ),

        # Maximum configurable lifetime: 15 minutes.
        # Default application lifetime: 10 minutes.

        CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '900 seconds'",
            name="maximum_lifetime"
        ),

        # Credentials can only be consumed during
        # their validity period.

        CheckConstraint(
            "consumed_at IS NULL OR ("
            "consumed_at >= created_at "
            "AND consumed_at < expires_at"
            ")",
            name="valid_consumption"
        ),

        # Invalidation cannot occur before issuance.

        CheckConstraint(
            "invalidated_at IS NULL "
            "OR invalidated_at >= created_at",
            name="valid_invalidation"
        ),

        # Consumed and invalidated are mutually
        # exclusive terminal states.

        CheckConstraint(
            "consumed_at IS NULL "
            "OR invalidated_at IS NULL",
            name="exclusive_terminal_state"
        ),

        # Efficient account-level credential retrieval.

        Index(
            "ix_password_reset_credentials_user_id",
            "user_id"
        ),

        # Efficient expiration and cleanup queries.

        Index(
            "ix_password_reset_credentials_expires_at",
            "expires_at"
        ),

        # Allow only one unresolved password reset
        # credential per user.

        Index(
            "uq_password_reset_credentials_open_user",
            "user_id",
            unique=True,
            postgresql_where=text(
                "consumed_at IS NULL "
                "AND invalidated_at IS NULL"
            )
        ),

    )

    # ======================================
    # 2. CREDENTIAL IDENTITY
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
    # 4. OTP VERIFICATION REFERENCE
    # ======================================

    # Each verified OTP challenge can authorize
    # at most one password reset credential.

    otp_challenge_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "docuflow.otp_challenges.id",
            ondelete="CASCADE"
        ),
        nullable=False,
        unique=True
    )

    # ======================================
    # 5. PROTECTED RESET TOKEN
    # ======================================

    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True
    )

    # ======================================
    # 6. CREDENTIAL LIFECYCLE
    # ======================================

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )


# ==========================================
# 7. AUTOMATED MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable, CreateIndex


    class PasswordResetModelTests(unittest.TestCase):

        def setUp(self):

            self.table = PasswordResetCredential.__table__

            self.columns = self.table.columns

            self.constraints = {
                constraint.name: str(constraint.sqltext)
                for constraint in self.table.constraints
                if isinstance(
                    constraint,
                    CheckConstraint
                )
            }

            self.indexes = {
                index.name: index
                for index in self.table.indexes
            }

        def test_table_name_and_schema(self):

            self.assertEqual(
                self.table.name,
                "password_reset_credentials"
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
                    "otp_challenge_id",
                    "token_hash",
                    "created_at",
                    "expires_at",
                    "consumed_at",
                    "invalidated_at"
                }
            )

            self.assertNotIn("password", self.columns)
            self.assertNotIn("otp_code", self.columns)
            self.assertNotIn("token", self.columns)

        def test_uuid_primary_key(self):

            column = self.columns.id

            self.assertTrue(column.primary_key)

            self.assertIsInstance(
                column.type,
                Uuid
            )

            self.assertTrue(column.type.as_uuid)

            self.assertIsNotNone(column.default)

        def test_user_foreign_key(self):

            column = self.columns.user_id

            foreign_keys = list(column.foreign_keys)

            self.assertEqual(len(foreign_keys), 1)

            foreign_key = foreign_keys[0]

            self.assertIs(
                foreign_key.column,
                User.__table__.columns.id
            )

            self.assertEqual(
                foreign_key.ondelete,
                "CASCADE"
            )

            self.assertFalse(column.nullable)

        def test_otp_challenge_foreign_key(self):

            column = self.columns.otp_challenge_id

            foreign_keys = list(column.foreign_keys)

            self.assertEqual(len(foreign_keys), 1)

            foreign_key = foreign_keys[0]

            self.assertIs(
                foreign_key.column,
                OTPChallenge.__table__.columns.id
            )

            self.assertEqual(
                foreign_key.ondelete,
                "CASCADE"
            )

            self.assertFalse(column.nullable)

        def test_token_hash_column(self):

            column = self.columns.token_hash

            self.assertEqual(column.type.length, 64)

            self.assertFalse(column.nullable)

        def test_unique_token_and_challenge(self):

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
                {
                    ("token_hash",),
                    ("otp_challenge_id",)
                }
            )

        def test_expected_check_constraints(self):

            expected = {
                "token_hash_format",
                "expiration_after_creation",
                "maximum_lifetime",
                "valid_consumption",
                "valid_invalidation",
                "exclusive_terminal_state"
            }

            self.assertEqual(
                set(self.constraints),
                {
                    f"ck_password_reset_credentials_{name}"
                    for name in expected
                }
            )

        def test_token_hash_format_constraint(self):

            self.assertIn(
                "^[0-9a-f]{64}$",
                self.constraints[
                    "ck_password_reset_credentials_token_hash_format"
                ]
            )

        def test_expiration_constraint(self):

            self.assertIn(
                "expires_at > created_at",
                self.constraints[
                    "ck_password_reset_credentials_expiration_after_creation"
                ]
            )

        def test_maximum_lifetime_constraint(self):

            self.assertIn(
                "INTERVAL '900 seconds'",
                self.constraints[
                    "ck_password_reset_credentials_maximum_lifetime"
                ]
            )

        def test_consumption_constraint(self):

            constraint = self.constraints[
                "ck_password_reset_credentials_valid_consumption"
            ]

            for condition in (
                "consumed_at IS NULL",
                "consumed_at >= created_at",
                "consumed_at < expires_at"
            ):

                self.assertIn(
                    condition,
                    constraint
                )

        def test_invalidation_constraint(self):

            constraint = self.constraints[
                "ck_password_reset_credentials_valid_invalidation"
            ]

            self.assertIn(
                "invalidated_at IS NULL",
                constraint
            )

            self.assertIn(
                "invalidated_at >= created_at",
                constraint
            )

        def test_exclusive_terminal_state(self):

            self.assertEqual(
                self.constraints[
                    "ck_password_reset_credentials_exclusive_terminal_state"
                ],
                "consumed_at IS NULL "
                "OR invalidated_at IS NULL"
            )

        def test_timezone_aware_timestamps(self):

            optional = {
                "consumed_at",
                "invalidated_at"
            }

            for field_name in (
                "created_at",
                "expires_at",
                "consumed_at",
                "invalidated_at"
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

                    self.assertEqual(
                        column.nullable,
                        field_name in optional
                    )

            self.assertIsNotNone(
                self.columns.created_at.server_default
            )

        def test_expected_indexes(self):

            indexes = {
                name: tuple(index.columns.keys())
                for name, index in self.indexes.items()
            }

            self.assertEqual(
                indexes,
                {
                    "ix_password_reset_credentials_user_id":
                        ("user_id",),

                    "ix_password_reset_credentials_expires_at":
                        ("expires_at",),

                    "uq_password_reset_credentials_open_user":
                        ("user_id",)
                }
            )

        def test_single_unresolved_credential(self):

            index = self.indexes[
                "uq_password_reset_credentials_open_user"
            ]

            self.assertTrue(index.unique)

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
                "WHERE consumed_at IS NULL",
                ddl
            )

            self.assertIn(
                "invalidated_at IS NULL",
                ddl
            )

        def test_new_reset_credential_object(self):

            now = datetime.now(timezone.utc)

            user_id = uuid4()

            challenge_id = uuid4()

            credential = PasswordResetCredential(
                user_id=user_id,
                otp_challenge_id=challenge_id,
                token_hash="a" * 64,
                created_at=now,
                expires_at=now + timedelta(minutes=10)
            )

            self.assertEqual(
                credential.user_id,
                user_id
            )

            self.assertEqual(
                credential.otp_challenge_id,
                challenge_id
            )

            self.assertIsNone(
                credential.consumed_at
            )

            self.assertIsNone(
                credential.invalidated_at
            )

            self.assertEqual(
                credential.expires_at
                - credential.created_at,
                timedelta(minutes=10)
            )

        def test_consumed_credential_object(self):

            now = datetime.now(timezone.utc)

            credential = PasswordResetCredential(
                user_id=uuid4(),
                otp_challenge_id=uuid4(),
                token_hash="b" * 64,
                created_at=now,
                expires_at=now + timedelta(minutes=10),
                consumed_at=now + timedelta(minutes=2)
            )

            self.assertIsNotNone(
                credential.consumed_at
            )

            self.assertIsNone(
                credential.invalidated_at
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.password_reset_credentials",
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
                "UNIQUE (otp_challenge_id)",
                ddl
            )

            self.assertIn(
                "REFERENCES docuflow.users (id)",
                ddl
            )

            self.assertIn(
                "REFERENCES docuflow.otp_challenges (id)",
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