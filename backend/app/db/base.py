# DOCUFLOW AI - SQLALCHEMY DECLARATIVE BASE

import unittest

from sqlalchemy import (
    MetaData,
    Table,
    Column,
    Integer,
    String,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Index
)

from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column
)

from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql


# ==========================================
# 1. DATABASE SCHEMA
# ==========================================

# All application tables belong to our
# dedicated PostgreSQL schema.

DATABASE_SCHEMA = "docuflow"


# ==========================================
# 2. CONSTRAINT NAMING CONVENTIONS
# ==========================================

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": (
        "fk_%(table_name)s_"
        "%(column_0_N_name)s_"
        "%(referred_table_name)s"
    ),
    "pk": "pk_%(table_name)s"
}


def create_metadata() -> MetaData:
    """Create metadata with shared schema conventions."""

    return MetaData(
        schema=DATABASE_SCHEMA,
        naming_convention=NAMING_CONVENTION.copy()
    )


# ==========================================
# 3. SHARED DECLARATIVE BASE
# ==========================================

class Base(DeclarativeBase):
    """
    Common parent class for DocuFlow AI
    SQLAlchemy database models.
    """

    metadata = create_metadata()


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

class DatabaseBaseTests(unittest.TestCase):

    def setUp(self):

        # Independent metadata for every test.
        # Test tables must never pollute application metadata.

        self.metadata = create_metadata()

        self.parent = Table(
            "parent",
            self.metadata,
            Column("id", Integer, primary_key=True)
        )

        self.child = Table(
            "child",
            self.metadata,
            Column("id", Integer, primary_key=True),
            Column(
                "parent_id",
                Integer,
                ForeignKey("docuflow.parent.id"),
                nullable=False
            ),
            Column("reference", String(100), nullable=False),
            Column("amount", Integer, nullable=False),

            UniqueConstraint("reference"),

            CheckConstraint(
                "amount >= 0",
                name="nonnegative_amount"
            )
        )

        self.index = Index(
            None,
            self.child.c.parent_id
        )

    def test_default_schema(self):

        self.assertEqual(
            Base.metadata.schema,
            "docuflow"
        )

        self.assertEqual(
            self.child.schema,
            "docuflow"
        )

    def test_primary_key_naming(self):

        self.assertEqual(
            self.child.primary_key.name,
            "pk_child"
        )

    def test_foreign_key_naming(self):

        constraint = next(
            iter(self.child.foreign_key_constraints)
        )

        self.assertEqual(
            constraint.name,
            "fk_child_parent_id_parent"
        )

        foreign_key = next(iter(self.child.foreign_keys))

        self.assertIs(
            foreign_key.column,
            self.parent.c.id
        )

    def test_unique_constraint_naming(self):

        constraint = next(
            constraint
            for constraint in self.child.constraints
            if isinstance(constraint, UniqueConstraint)
        )

        self.assertEqual(
            constraint.name,
            "uq_child_reference"
        )

    def test_check_constraint_naming(self):

        constraint = next(
            constraint
            for constraint in self.child.constraints
            if isinstance(constraint, CheckConstraint)
        )

        self.assertEqual(
            constraint.name,
            "ck_child_nonnegative_amount"
        )

    def test_index_naming(self):

        self.assertEqual(
            self.index.name,
            "ix_child_parent_id"
        )

    def test_postgresql_sql_generation(self):

        # Generate PostgreSQL CREATE TABLE SQL
        # without connecting to the live database.

        ddl = str(
            CreateTable(self.child).compile(
                dialect=postgresql.dialect()
            )
        )

        self.assertIn(
            "CREATE TABLE docuflow.child",
            ddl
        )

        self.assertIn(
            "CONSTRAINT pk_child",
            ddl
        )

        self.assertIn(
            "CONSTRAINT fk_child_parent_id_parent",
            ddl
        )

        self.assertIn(
            "REFERENCES docuflow.parent",
            ddl
        )

    def test_declarative_model_mapping(self):

        # Use an isolated declarative base for this test.

        class TestBase(DeclarativeBase):

            metadata = create_metadata()

        class ExampleDocument(TestBase):

            __tablename__ = "example_documents"

            id: Mapped[int] = mapped_column(
                primary_key=True
            )

            filename: Mapped[str] = mapped_column(
                String(255),
                nullable=False
            )

        self.assertEqual(
            ExampleDocument.__table__.schema,
            "docuflow"
        )

        self.assertEqual(
            ExampleDocument.__table__.primary_key.name,
            "pk_example_documents"
        )

        document = ExampleDocument(
            id=1,
            filename="example.pdf"
        )

        self.assertEqual(
            document.filename,
            "example.pdf"
        )

        self.assertIn(
            "docuflow.example_documents",
            TestBase.metadata.tables
        )

    def test_metadata_isolation(self):

        self.assertIsNot(
            self.metadata,
            Base.metadata
        )

        self.assertNotIn(
            "docuflow.child",
            Base.metadata.tables
        )

    def test_application_base_starts_empty(self):

        # No permanent application models have
        # been registered at this development stage.

        self.assertEqual(
            len(Base.metadata.tables),
            0
        )


# ==========================================
# 5. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DECLARATIVE BASE TEST")
    print("=" * 65, flush=True)

    unittest.main(verbosity=2)
