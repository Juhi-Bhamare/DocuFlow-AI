# DOCUFLOW AI - USER DATABASE MODEL

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    String,
    UniqueConstraint,
    Uuid,
    false,
    func
)

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# ==========================================
# 1. USER MODEL
# ==========================================

class User(Base):

    __tablename__ = "users"

    __table_args__ = (

        # Preserve the existing email constraint.

        CheckConstraint(
            "email = btrim(email) "
            "AND char_length(email) > 0",
            name="email_nonblank"
        ),

        # Store canonical lowercase ASCII email identities.
        # Existing email uniqueness then prevents case variants.

        CheckConstraint(
            'email = lower(email COLLATE "C") '
            "AND octet_length(email) = char_length(email)",
            name="email_canonical"
        ),

        # Validate the database representation of phone numbers.

        CheckConstraint(
            "phone_number IS NULL OR "
            "phone_number ~ '^[+][1-9][0-9]{1,14}$'",
            name="phone_e164"
        ),

        # Reject empty or surrounding-space-only names.

        CheckConstraint(
            "full_name IS NULL OR "
            "(full_name = btrim(full_name) "
            "AND char_length(full_name) > 0)",
            name="full_name_nonblank"
        ),

        # Reject empty password hashes.

        CheckConstraint(
            "password_hash IS NULL OR "
            "char_length(btrim(password_hash)) > 0",
            name="password_hash_nonblank"
        ),

        # Phone verification requires a phone number.

        CheckConstraint(
            "phone_verified_at IS NULL "
            "OR phone_number IS NOT NULL",
            name="phone_verification_requires_number"
        ),

        # Active accounts must have complete authentication
        # information and both contact methods verified.

        CheckConstraint(
            "NOT is_active OR ("
            "full_name IS NOT NULL "
            "AND password_hash IS NOT NULL "
            "AND phone_number IS NOT NULL "
            "AND email_verified_at IS NOT NULL "
            "AND phone_verified_at IS NOT NULL"
            ")",
            name="active_account_complete"
        ),

    )

    # ======================================
    # 2. EXISTING ACCOUNT FIELDS
    # ======================================

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    email: Mapped[str] = mapped_column(
        String(254),
        nullable=False,
        unique=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    # ======================================
    # 3. USER PROFILE
    # ======================================

    full_name: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True
    )

    # ======================================
    # 4. PASSWORD SECURITY
    # ======================================

    password_hash: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True
    )

    # ======================================
    # 5. MOBILE NUMBER
    # ======================================

    phone_number: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        unique=True
    )

    # ======================================
    # 6. CONTACT VERIFICATION
    # ======================================

    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    phone_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    # ======================================
    # 7. ACCOUNT ACTIVATION
    # ======================================

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false()
    )

    # ======================================
    # 8. AUDIT TIMESTAMP
    # ======================================

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )


# ==========================================
# 9. AUTOMATED USER MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable


    class UserModelTests(unittest.TestCase):

        def setUp(self):

            self.table = User.__table__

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
                "users"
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
                    "email",
                    "created_at",
                    "full_name",
                    "password_hash",
                    "phone_number",
                    "email_verified_at",
                    "phone_verified_at",
                    "is_active",
                    "updated_at"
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

            self.assertEqual(
                list(self.table.primary_key.columns.keys()),
                ["id"]
            )

        def test_email_column(self):

            self.assertFalse(
                self.columns.email.nullable
            )

            self.assertEqual(
                self.columns.email.type.length,
                254
            )

        def test_unique_contact_constraints(self):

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
                    ("email",),
                    ("phone_number",)
                }
            )

        def test_expected_check_constraints(self):

            self.assertEqual(
                set(self.check_constraints),
                {
                    "ck_users_email_nonblank",
                    "ck_users_email_canonical",
                    "ck_users_phone_e164",
                    "ck_users_full_name_nonblank",
                    "ck_users_password_hash_nonblank",
                    "ck_users_phone_verification_requires_number",
                    "ck_users_active_account_complete"
                }
            )

        def test_legacy_fields_nullable(self):

            legacy_nullable_fields = (
                "full_name",
                "password_hash",
                "phone_number",
                "email_verified_at",
                "phone_verified_at"
            )

            for field_name in legacy_nullable_fields:

                with self.subTest(field=field_name):

                    self.assertTrue(
                        self.columns[field_name].nullable
                    )

        def test_active_account_constraint(self):

            constraint = self.check_constraints[
                "ck_users_active_account_complete"
            ]

            self.assertIn(
                "NOT is_active",
                constraint
            )

            for field_name in (
                "full_name",
                "password_hash",
                "phone_number",
                "email_verified_at",
                "phone_verified_at"
            ):

                self.assertIn(
                    f"{field_name} IS NOT NULL",
                    constraint
                )

        def test_phone_column_and_format(self):

            self.assertEqual(
                self.columns.phone_number.type.length,
                16
            )

            constraint = self.check_constraints[
                "ck_users_phone_e164"
            ]

            self.assertIn(
                "^[+][1-9][0-9]{1,14}$",
                constraint
            )

        def test_email_canonical_constraint(self):

            constraint = self.check_constraints[
                "ck_users_email_canonical"
            ]

            self.assertIn(
                'lower(email COLLATE "C")',
                constraint
            )

            self.assertIn(
                "octet_length(email) = char_length(email)",
                constraint
            )

        def test_existing_email_nonblank_constraint(self):

            constraint = self.check_constraints[
                "ck_users_email_nonblank"
            ]

            self.assertIn(
                "email = btrim(email)",
                constraint
            )

            self.assertIn(
                "char_length(email) > 0",
                constraint
            )

        def test_phone_verification_constraint(self):

            constraint = self.check_constraints[
                "ck_users_phone_verification_requires_number"
            ]

            self.assertIn(
                "phone_verified_at IS NULL",
                constraint
            )

            self.assertIn(
                "phone_number IS NOT NULL",
                constraint
            )

        def test_full_name_column_and_constraint(self):

            self.assertEqual(
                self.columns.full_name.type.length,
                120
            )

            constraint = self.check_constraints[
                "ck_users_full_name_nonblank"
            ]

            self.assertIn(
                "char_length(full_name) > 0",
                constraint
            )

        def test_password_hash_column_and_constraint(self):

            self.assertEqual(
                self.columns.password_hash.type.length,
                255
            )

            constraint = self.check_constraints[
                "ck_users_password_hash_nonblank"
            ]

            self.assertIn(
                "char_length(btrim(password_hash)) > 0",
                constraint
            )

        def test_timezone_aware_timestamps(self):

            timestamp_fields = (
                "created_at",
                "updated_at",
                "email_verified_at",
                "phone_verified_at"
            )

            for field_name in timestamp_fields:

                with self.subTest(field=field_name):

                    column = self.columns[field_name]

                    self.assertIsInstance(
                        column.type,
                        DateTime
                    )

                    self.assertTrue(
                        column.type.timezone
                    )

            self.assertFalse(
                self.columns.created_at.nullable
            )

            self.assertFalse(
                self.columns.updated_at.nullable
            )

            self.assertIsNotNone(
                self.columns.created_at.server_default
            )

            self.assertIsNotNone(
                self.columns.updated_at.server_default
            )

            self.assertIsNotNone(
                self.columns.updated_at.onupdate
            )

        def test_inactive_account_defaults(self):

            column = self.columns.is_active

            self.assertIsInstance(
                column.type,
                Boolean
            )

            self.assertFalse(
                column.nullable
            )

            self.assertIs(
                column.default.arg,
                False
            )

            self.assertEqual(
                str(column.server_default.arg).lower(),
                "false"
            )

        def test_legacy_user_object_compatibility(self):

            user = User(
                email="developer@docuflow.local"
            )

            self.assertEqual(
                user.email,
                "developer@docuflow.local"
            )

            self.assertIsNone(
                user.password_hash
            )

            self.assertIsNone(
                user.phone_number
            )

            self.assertIsNone(
                user.email_verified_at
            )

            self.assertIsNone(
                user.phone_verified_at
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.users",
                ddl
            )

            self.assertIn(
                "PRIMARY KEY (id)",
                ddl
            )

            self.assertIn(
                "UNIQUE (email)",
                ddl
            )

            self.assertIn(
                "UNIQUE (phone_number)",
                ddl
            )

            self.assertIn(
                "BOOLEAN DEFAULT false NOT NULL",
                ddl
            )

            self.assertIn(
                "TIMESTAMP WITH TIME ZONE",
                ddl
            )

            for constraint_name in self.check_constraints:

                self.assertIn(
                    constraint_name,
                    ddl
                )


    unittest.main(verbosity=2)