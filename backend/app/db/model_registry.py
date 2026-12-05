# DOCUFLOW AI - DATABASE MODEL REGISTRY

import unittest

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.orm import configure_mappers

# Import the shared declarative base.
from .base import Base, DATABASE_SCHEMA

# Import every application database model.
from .user_model import User
from .document_model import Document
from .document_fingerprint_model import DocumentFingerprintRecord
from .invoice_model import InvoiceRecord
from .receipt_model import ReceiptRecord
from .processing_history_model import ProcessingHistoryRecord
from .document_review_model import DocumentReviewRecord
from .duplicate_match_model import DuplicateMatchRecord


# ==========================================
# 1. CENTRAL MODEL REGISTRY
# ==========================================

ALL_MODELS = (
    User,
    Document,
    DocumentFingerprintRecord,
    InvoiceRecord,
    ReceiptRecord,
    ProcessingHistoryRecord,
    DocumentReviewRecord,
    DuplicateMatchRecord
)

# Alembic will use this metadata during migration.
target_metadata = Base.metadata


# ==========================================
# 2. COMBINED MODEL TESTS
# ==========================================

class ModelRegistryTests(unittest.TestCase):

    def setUp(self):
        self.metadata = target_metadata

    def test_model_count(self):
        self.assertEqual(len(ALL_MODELS), 8)

    def test_table_count(self):
        self.assertEqual(len(self.metadata.tables), 8)

    def test_expected_tables(self):

        expected = {
            "docuflow.users",
            "docuflow.documents",
            "docuflow.document_fingerprints",
            "docuflow.invoices",
            "docuflow.receipts",
            "docuflow.processing_history",
            "docuflow.document_reviews",
            "docuflow.duplicate_matches"
        }

        self.assertEqual(
            set(self.metadata.tables),
            expected
        )

    def test_shared_metadata(self):

        for model in ALL_MODELS:
            with self.subTest(model=model.__name__):
                self.assertIs(
                    model.__table__.metadata,
                    self.metadata
                )

    def test_schema_consistency(self):

        for table in self.metadata.tables.values():
            with self.subTest(table=table.name):
                self.assertEqual(
                    table.schema,
                    DATABASE_SCHEMA
                )

    def test_all_tables_have_primary_keys(self):

        for table in self.metadata.tables.values():
            with self.subTest(table=table.name):
                self.assertGreater(
                    len(table.primary_key.columns),
                    0
                )

    def test_all_foreign_keys_resolve(self):

        for table in self.metadata.tables.values():

            for foreign_key in table.foreign_keys:

                with self.subTest(
                    reference=foreign_key.target_fullname
                ):

                    referenced_table = foreign_key.column.table

                    self.assertIn(
                        referenced_table.key,
                        self.metadata.tables
                    )

    def test_foreign_key_count(self):

        total = sum(
            len(table.foreign_key_constraints)
            for table in self.metadata.tables.values()
        )

        self.assertEqual(total, 9)

    def test_dependency_order(self):

        ordered_tables = [
            table.key
            for table in self.metadata.sorted_tables
        ]

        for table in self.metadata.sorted_tables:

            for foreign_key in table.foreign_keys:

                parent = foreign_key.column.table

                self.assertLess(
                    ordered_tables.index(parent.key),
                    ordered_tables.index(table.key)
                )

    def test_unique_constraint_names(self):

        names = [
            constraint.name
            for table in self.metadata.tables.values()
            for constraint in table.constraints
        ]

        self.assertTrue(all(names))

        self.assertEqual(
            len(names),
            len(set(names))
        )

    def test_index_names_are_unique(self):

        names = [
            index.name
            for table in self.metadata.tables.values()
            for index in table.indexes
        ]

        self.assertTrue(all(names))

        self.assertEqual(
            len(names),
            len(set(names))
        )

    def test_mapper_configuration(self):

        # Validate SQLAlchemy ORM mappings.
        configure_mappers()

        for model in ALL_MODELS:

            self.assertIs(
                model.__mapper__.local_table,
                model.__table__
            )

    def test_postgresql_table_compilation(self):

        dialect = postgresql.dialect()

        for table in self.metadata.sorted_tables:

            with self.subTest(table=table.name):

                ddl = str(
                    CreateTable(table).compile(
                        dialect=dialect
                    )
                )

                self.assertIn(
                    f"CREATE TABLE {table.fullname}",
                    ddl
                )

    def test_postgresql_index_compilation(self):

        dialect = postgresql.dialect()

        for table in self.metadata.tables.values():

            for index in table.indexes:

                with self.subTest(index=index.name):

                    ddl = str(
                        CreateIndex(index).compile(
                            dialect=dialect
                        )
                    )

                    self.assertIn("CREATE INDEX", ddl)

                    self.assertIn(
                        table.fullname,
                        ddl
                    )

    def test_no_unexpected_database_tables(self):

        for table in self.metadata.tables.values():

            self.assertFalse(
                table.name.startswith("storage_test_")
            )

            self.assertNotEqual(
                table.name,
                "example_documents"
            )


# ==========================================
# 3. DATABASE STRUCTURE SUMMARY
# ==========================================

def print_database_summary():

    print("\n" + "=" * 65)
    print("DOCUFLOW AI - COMBINED DATABASE STRUCTURE")
    print("=" * 65)

    total_columns = 0
    total_constraints = 0
    total_foreign_keys = 0
    total_indexes = 0

    for number, table in enumerate(
        target_metadata.sorted_tables,
        start=1
    ):

        columns = len(table.columns)
        constraints = len(table.constraints)
        foreign_keys = len(table.foreign_key_constraints)
        indexes = len(table.indexes)

        total_columns += columns
        total_constraints += constraints
        total_foreign_keys += foreign_keys
        total_indexes += indexes

        print(f"\n{number}. {table.fullname}")
        print(f"   Columns: {columns}")
        print(f"   Constraints: {constraints}")
        print(f"   Foreign Keys: {foreign_keys}")
        print(f"   Explicit Indexes: {indexes}")

    print("\n" + "=" * 65)
    print("FINAL DATABASE MODEL SUMMARY")
    print("=" * 65)

    print("Database Schema:", DATABASE_SCHEMA)
    print("Registered Models:", len(ALL_MODELS))
    print("Registered Tables:", len(target_metadata.tables))
    print("Total Columns:", total_columns)
    print("Total Constraints:", total_constraints)
    print("Total Foreign Keys:", total_foreign_keys)
    print("Total Explicit Indexes:", total_indexes)

    print("\nCombined Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("Metadata Ready for Migration Configuration: YES")
    print("=" * 65)


# ==========================================
# 4. RUN VERIFICATION
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - MODEL REGISTRY TEST")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():
        raise SystemExit(1)

    print_database_summary()