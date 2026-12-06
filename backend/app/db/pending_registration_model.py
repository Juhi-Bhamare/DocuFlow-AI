# DOCUFLOW AI - PENDING REGISTRATION MODEL

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func
)

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# ==========================================
# 1. PENDING REGISTRATION MODEL
# ==========================================

class PendingRegistration(Base):

    __tablename__ = "pending_registrations"

    __table_args__ = (

        # Store only SHA-256 credential hashes.

        CheckConstraint(
            "registration_token_hash ~ '^[0-9a-f]{64}$'",
            name="token_hash_format"
        ),

        # Require a nonempty normalized name.

        CheckConstraint(
            "full_name = btrim(full_name) "
            "AND char_length(full_name) > 0",
            name="full_name_nonblank"
        ),

        # Require a canonical lowercase ASCII email.

        CheckConstraint(
            "email = btrim(email) "
            "AND char_length(email) > 0 "
            'AND email = lower(email COLLATE "C") '
            "AND octet_length(email) = char_length(email)",
            name="email_canonical"
        ),

        # Require E.164 mobile number representation.

        CheckConstraint(
            "phone_number ~ '^[+][1-9][0-9]{1,14}$'",
            name="phone_e164"
        ),

        # Registration must expire after creation.

        CheckConstraint(
            "expires_at > created_at",
            name="expiration_after_creation"
        ),

        # Absolute maximum registration lifetime.
        # Default configuration is 30 minutes.

        CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '1 hour'",
            name="maximum_lifetime"
        ),

        # Email verification must occur during
        # the registration validity period.

        CheckConstraint(
            "email_verified_at IS NULL OR ("
            "email_verified_at >= created_at "
            "AND email_verified_at < expires_at"
            ")",
            name="email_verification_validity"
        ),

        # Phone verification must occur after
        # successful email verification.

        CheckConstraint(
            "phone_verified_at IS NULL OR ("
            "email_verified_at IS NOT NULL "
            "AND phone_verified_at >= email_verified_at "
            "AND phone_verified_at < expires_at"
            ")",
            name="phone_verification_order"
        ),

        # Registration can only be consumed after
        # both contact methods have been verified.

        CheckConstraint(
            "consumed_at IS NULL OR ("
            "email_verified_at IS NOT NULL "
            "AND phone_verified_at IS NOT NULL "
            "AND consumed_at >= phone_verified_at "
            "AND consumed_at < expires_at"
            ")",
            name="consumption_requires_verification"
        ),

        # Efficient lookup of registration attempts.

        Index(
            "ix_pending_registrations_email",
            "email"
        ),

        Index(
            "ix_pending_registrations_phone_number",
            "phone_number"
        ),

        # Efficient expired registration cleanup.

        Index(
            "ix_pending_registrations_expires_at",
            "expires_at"
        ),

    )

    # ======================================
    # 2. REGISTRATION IDENTITY
    # ======================================

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    # ======================================
    # 3. REGISTRATION CREDENTIAL
    # ======================================

    registration_token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True
    )

    # ======================================
    # 4. TEMPORARY USER DETAILS
    # ======================================

    full_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False
    )

    email: Mapped[str] = mapped_column(
        String(254),
        nullable=False
    )

    phone_number: Mapped[str] = mapped_column(
        String(16),
        nullable=False
    )

    # ======================================
    # 5. CONTACT VERIFICATION
    # ======================================

    email_verified_at: Mapped[datetime | None] = (
        mapped_column(
            DateTime(timezone=True),
            nullable=True
        )
    )

    phone_verified_at: Mapped[datetime | None] = (
        mapped_column(
            DateTime(timezone=True),
            nullable=True
        )
    )

    # ======================================
    # 6. REGISTRATION LIFECYCLE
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


# ==========================================
# 7. AUTOMATED MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable


    class PendingRegistrationModelTests(unittest.TestCase):

        def setUp(self):

            self.table = PendingRegistration.__table__
            self.columns = self.table.columns

            self.constraints = {
                constraint.name: str(constraint.sqltext)
                for constraint in self.table.constraints
                if isinstance(constraint, CheckConstraint)
            }

        def test_table_name_and_schema(self):

            self.assertEqual(
                self.table.name,
                "pending_registrations"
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
                    "registration_token_hash",
                    "full_name",
                    "email",
                    "phone_number",
                    "email_verified_at",
                    "phone_verified_at",
                    "created_at",
                    "expires_at",
                    "consumed_at"
                }
            )

            self.assertNotIn("password", self.columns)

            self.assertNotIn(
                "password_hash",
                self.columns
            )

        def test_uuid_primary_key(self):

            column = self.columns.id

            self.assertTrue(column.primary_key)
            self.assertIsInstance(column.type, Uuid)
            self.assertTrue(column.type.as_uuid)
            self.assertIsNotNone(column.default)

        def test_registration_token_protection(self):

            column = self.columns.registration_token_hash

            self.assertEqual(column.type.length, 64)
            self.assertFalse(column.nullable)

            unique_columns = {
                tuple(constraint.columns.keys())
                for constraint in self.table.constraints
                if isinstance(constraint, UniqueConstraint)
            }

            self.assertEqual(
                unique_columns,
                {("registration_token_hash",)}
            )

            self.assertIn(
                "^[0-9a-f]{64}$",
                self.constraints[
                    "ck_pending_registrations_token_hash_format"
                ]
            )

        def test_required_contact_details(self):

            expected_lengths = {
                "full_name": 120,
                "email": 254,
                "phone_number": 16
            }

            for field_name, length in (
                expected_lengths.items()
            ):

                with self.subTest(field=field_name):

                    column = self.columns[field_name]

                    self.assertFalse(column.nullable)

                    self.assertEqual(
                        column.type.length,
                        length
                    )

        def test_timezone_aware_timestamps(self):

            required = (
                "created_at",
                "expires_at"
            )

            optional = (
                "email_verified_at",
                "phone_verified_at",
                "consumed_at"
            )

            for name in required + optional:

                with self.subTest(field=name):

                    column = self.columns[name]

                    self.assertIsInstance(
                        column.type,
                        DateTime
                    )

                    self.assertTrue(column.type.timezone)

                    self.assertEqual(
                        column.nullable,
                        name in optional
                    )

            self.assertIsNotNone(
                self.columns.created_at.server_default
            )

        def test_security_constraints(self):

            expected_constraints = {
                "token_hash_format",
                "full_name_nonblank",
                "email_canonical",
                "phone_e164",
                "expiration_after_creation",
                "maximum_lifetime",
                "email_verification_validity",
                "phone_verification_order",
                "consumption_requires_verification"
            }

            self.assertEqual(
                set(self.constraints),
                {
                    f"ck_pending_registrations_{name}"
                    for name in expected_constraints
                }
            )

            self.assertIn(
                "INTERVAL '1 hour'",
                self.constraints[
                    "ck_pending_registrations_maximum_lifetime"
                ]
            )

            phone_constraint = self.constraints[
                "ck_pending_registrations_phone_verification_order"
            ]

            self.assertIn(
                "email_verified_at IS NOT NULL",
                phone_constraint
            )

            self.assertIn(
                "phone_verified_at >= email_verified_at",
                phone_constraint
            )

            consumption_constraint = self.constraints[
                "ck_pending_registrations_consumption_requires_verification"
            ]

            for condition in (
                "email_verified_at IS NOT NULL",
                "phone_verified_at IS NOT NULL",
                "consumed_at >= phone_verified_at",
                "consumed_at < expires_at"
            ):

                self.assertIn(
                    condition,
                    consumption_constraint
                )

        def test_expected_indexes(self):

            indexes = {
                index.name: tuple(index.columns.keys())
                for index in self.table.indexes
            }

            self.assertEqual(
                indexes,
                {
                    "ix_pending_registrations_email":
                        ("email",),

                    "ix_pending_registrations_phone_number":
                        ("phone_number",),

                    "ix_pending_registrations_expires_at":
                        ("expires_at",)
                }
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.pending_registrations",
                ddl
            )

            self.assertIn(
                "PRIMARY KEY (id)",
                ddl
            )

            self.assertIn(
                "UNIQUE (registration_token_hash)",
                ddl
            )

            self.assertIn(
                "TIMESTAMP WITH TIME ZONE",
                ddl
            )

            for name in self.constraints:

                self.assertIn(name, ddl)

        def test_pending_registration_object(self):

            now = datetime.now(timezone.utc)

            registration = PendingRegistration(
                full_name="Example Customer",
                email="customer@example.com",
                phone_number="+918123456789",
                registration_token_hash="a" * 64,
                created_at=now,
                expires_at=now + timedelta(minutes=30)
            )

            self.assertEqual(
                registration.full_name,
                "Example Customer"
            )

            self.assertIsNone(
                registration.email_verified_at
            )

            self.assertIsNone(
                registration.phone_verified_at
            )

            self.assertIsNone(
                registration.consumed_at
            )

            self.assertEqual(
                registration.expires_at
                - registration.created_at,
                timedelta(minutes=30)
            )


    unittest.main(verbosity=2)