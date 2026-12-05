# DOCUFLOW AI - USER DATABASE MODEL

import unittest

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    String,
    UniqueConstraint,
    Uuid,
    func
)

from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from .base import Base


# ==========================================
# 1. USER DATABASE MODEL
# ==========================================

class User(Base):
    """Represent an account and document ownership scope."""

    __tablename__ = "users"

    __table_args__ = (
        CheckConstraint(
            "email = btrim(email) AND char_length(email) > 0",
            name="email_nonblank"
        ),
    )

    # Generate a random UUID for each new user.
    # The default is applied during database insertion.

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    # Store a unique account email address.
    # Email validation and normalization will be
    # implemented in the authentication layer.

    email: Mapped[str] = mapped_column(
        String(254),
        nullable=False,
        unique=True
    )

    # PostgreSQL generates the creation timestamp.

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )


# ==========================================
# 2. AUTOMATED MODEL TESTS
# ==========================================

class UserModelTests(unittest.TestCase):

    def setUp(self):
        self.table = User.__table__

    def test_table_name_and_schema(self):

        self.assertEqual(self.table.name, "users")

        self.assertEqual(
            self.table.schema,
            "docuflow"
        )

    def test_primary_key_configuration(self):

        self.assertTrue(
            self.table.c.id.primary_key
        )

        self.assertEqual(
            self.table.primary_key.name,
            "pk_users"
        )

    def test_uuid_configuration(self):

        column = self.table.c.id

        self.assertIsInstance(column.type, Uuid)

        self.assertTrue(column.type.as_uuid)

        self.assertTrue(column.default.is_callable)

        self.assertFalse(column.nullable)

    def test_email_column_configuration(self):

        column = self.table.c.email

        self.assertIsInstance(column.type, String)

        self.assertEqual(column.type.length, 254)

        self.assertFalse(column.nullable)

    def test_unique_email_constraint(self):

        constraints = [
            constraint
            for constraint in self.table.constraints
            if isinstance(constraint, UniqueConstraint)
        ]

        self.assertEqual(len(constraints), 1)

        self.assertEqual(
            constraints[0].name,
            "uq_users_email"
        )

        self.assertEqual(
            list(constraints[0].columns.keys()),
            ["email"]
        )

    def test_email_check_constraint(self):

        constraints = [
            constraint
            for constraint in self.table.constraints
            if isinstance(constraint, CheckConstraint)
        ]

        self.assertEqual(len(constraints), 1)

        self.assertEqual(
            constraints[0].name,
            "ck_users_email_nonblank"
        )

        self.assertIn(
            "char_length(email) > 0",
            str(constraints[0].sqltext)
        )

    def test_timestamp_configuration(self):

        column = self.table.c.created_at

        self.assertIsInstance(
            column.type,
            DateTime
        )

        self.assertTrue(column.type.timezone)

        self.assertFalse(column.nullable)

        self.assertIsNotNone(
            column.server_default
        )

    def test_user_object_creation(self):

        user_id = uuid4()

        user = User(
            id=user_id,
            email="synthetic@example.com"
        )

        self.assertEqual(user.id, user_id)

        self.assertIsInstance(user.id, UUID)

        self.assertEqual(
            user.email,
            "synthetic@example.com"
        )

    def test_shared_metadata_registration(self):

        self.assertIn(
            "docuflow.users",
            Base.metadata.tables
        )

        self.assertIs(
            Base.metadata.tables["docuflow.users"],
            self.table
        )

    def test_postgresql_sql_generation(self):

        ddl = str(
            CreateTable(self.table).compile(
                dialect=postgresql.dialect()
            )
        )

        self.assertIn(
            "CREATE TABLE docuflow.users",
            ddl
        )

        self.assertIn("UUID", ddl)

        self.assertIn("VARCHAR(254)", ddl)

        self.assertIn(
            "TIMESTAMP WITH TIME ZONE",
            ddl
        )

        self.assertIn(
            "CONSTRAINT pk_users",
            ddl
        )

        self.assertIn(
            "CONSTRAINT uq_users_email",
            ddl
        )

        self.assertIn(
            "CONSTRAINT ck_users_email_nonblank",
            ddl
        )


# ==========================================
# 3. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - USER MODEL TEST")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():
        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("GENERATED POSTGRESQL TABLE DEFINITION")
    print("=" * 65)

    print(
        CreateTable(User.__table__).compile(
            dialect=postgresql.dialect()
        )
    )

    print("User Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("=" * 65)
