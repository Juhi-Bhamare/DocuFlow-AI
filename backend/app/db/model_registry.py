# DOCUFLOW AI - DATABASE MODEL REGISTRY

import unittest

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.orm import configure_mappers

from .base import Base, DATABASE_SCHEMA


# ==========================================
# 1. EXISTING APPLICATION MODELS
# ==========================================

from .user_model import User
from .document_model import Document

from .document_fingerprint_model import (
    DocumentFingerprintRecord
)

from .invoice_model import InvoiceRecord
from .receipt_model import ReceiptRecord

from .processing_history_model import (
    ProcessingHistoryRecord
)

from .document_review_model import DocumentReviewRecord
from .duplicate_match_model import DuplicateMatchRecord


# ==========================================
# 2. AUTHENTICATION MODELS
# ==========================================

from .auth_session_model import AuthSession
from .auth_refresh_token_model import AuthRefreshToken

from .pending_registration_model import (
    PendingRegistration
)

from .otp_challenge_model import OTPChallenge

from .password_reset_model import (
    PasswordResetCredential
)

from .auth_rate_limit_model import AuthRateLimit
from .user_preferences_model import UserPreferences
from .document_chunk_model import DocumentChunk
from .conversation_model import DocumentConversation, ConversationTurn


# ==========================================
# 3. CENTRAL MODEL REGISTRY
# ==========================================

ALL_MODELS = (
    User,
    Document,
    DocumentFingerprintRecord,
    InvoiceRecord,
    ReceiptRecord,
    ProcessingHistoryRecord,
    DocumentReviewRecord,
    DuplicateMatchRecord,
    AuthSession,
    AuthRefreshToken,
    PendingRegistration,
    OTPChallenge,
    PasswordResetCredential,
    AuthRateLimit,
    UserPreferences,
    DocumentChunk,
    DocumentConversation,
    ConversationTurn
)

# Alembic uses this metadata for migrations.

target_metadata = Base.metadata


# ==========================================
# 4. EXPECTED DATABASE STRUCTURE
# ==========================================

EXPECTED_TABLE_COUNT = 18
EXPECTED_COLUMN_COUNT = 153
EXPECTED_CONSTRAINT_COUNT = 155
EXPECTED_FOREIGN_KEY_COUNT = 19
EXPECTED_INDEX_COUNT = 28

EXPECTED_TABLES = {
    "docuflow.users",
    "docuflow.documents",
    "docuflow.document_fingerprints",
    "docuflow.invoices",
    "docuflow.receipts",
    "docuflow.processing_history",
    "docuflow.document_reviews",
    "docuflow.duplicate_matches",
    "docuflow.auth_sessions",
    "docuflow.auth_refresh_tokens",
    "docuflow.pending_registrations",
    "docuflow.otp_challenges",
    "docuflow.password_reset_credentials",
    "docuflow.auth_rate_limits",
    "docuflow.user_preferences",
    "docuflow.document_chunks",
    "docuflow.document_conversations",
    "docuflow.conversation_turns"
}

EXPECTED_PARTIAL_UNIQUE_INDEXES = {
    "uq_auth_refresh_tokens_unconsumed_session",
    "uq_otp_challenges_open_registration",
    "uq_otp_challenges_open_user_purpose",
    "uq_password_reset_credentials_open_user"
}


# ==========================================
# 5. COMBINED MODEL TESTS
# ==========================================

class ModelRegistryTests(unittest.TestCase):

    def setUp(self):

        self.metadata = target_metadata

    def test_model_count(self):

        self.assertEqual(
            len(ALL_MODELS),
            EXPECTED_TABLE_COUNT
        )

        self.assertEqual(
            len(set(ALL_MODELS)),
            EXPECTED_TABLE_COUNT
        )

    def test_table_count(self):

        self.assertEqual(
            len(self.metadata.tables),
            EXPECTED_TABLE_COUNT
        )

    def test_expected_tables(self):

        self.assertEqual(
            set(self.metadata.tables),
            EXPECTED_TABLES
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

                    referenced_table = (
                        foreign_key.column.table
                    )

                    self.assertIn(
                        referenced_table.key,
                        self.metadata.tables
                    )

    def test_foreign_key_count(self):

        total = sum(
            len(table.foreign_key_constraints)
            for table in self.metadata.tables.values()
        )

        self.assertEqual(
            total,
            EXPECTED_FOREIGN_KEY_COUNT
        )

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

                    expected_prefix = (
                        "CREATE UNIQUE INDEX"
                        if index.unique
                        else "CREATE INDEX"
                    )

                    self.assertIn(
                        expected_prefix,
                        ddl
                    )

                    self.assertIn(
                        table.fullname,
                        ddl
                    )

    def test_partial_unique_indexes(self):

        partial_indexes = {
            index.name: index

            for table in self.metadata.tables.values()
            for index in table.indexes

            if (
                index.unique
                and index.dialect_options[
                    "postgresql"
                ]["where"] is not None
            )
        }

        self.assertEqual(
            set(partial_indexes),
            EXPECTED_PARTIAL_UNIQUE_INDEXES
        )

        dialect = postgresql.dialect()

        for name, index in partial_indexes.items():

            with self.subTest(index=name):

                ddl = str(
                    CreateIndex(index).compile(
                        dialect=dialect
                    )
                )

                self.assertIn(
                    "CREATE UNIQUE INDEX",
                    ddl
                )

                self.assertIn("WHERE", ddl)

    def test_no_unexpected_database_tables(self):

        for table in self.metadata.tables.values():

            self.assertFalse(
                table.name.startswith("storage_test_")
            )

            self.assertNotEqual(
                table.name,
                "example_documents"
            )

    def test_database_structure_counts(self):

        tables = self.metadata.tables.values()

        total_columns = sum(
            len(table.columns)
            for table in tables
        )

        total_constraints = sum(
            len(table.constraints)
            for table in tables
        )

        total_indexes = sum(
            len(table.indexes)
            for table in tables
        )

        self.assertEqual(
            total_columns,
            EXPECTED_COLUMN_COUNT
        )

        self.assertEqual(
            total_constraints,
            EXPECTED_CONSTRAINT_COUNT
        )

        self.assertEqual(
            total_indexes,
            EXPECTED_INDEX_COUNT
        )

    def test_rate_limit_model_registration(self):

        self.assertIn(
            AuthRateLimit,
            ALL_MODELS
        )

        table = self.metadata.tables[
            "docuflow.auth_rate_limits"
        ]

        self.assertIs(
            table,
            AuthRateLimit.__table__
        )

        self.assertEqual(
            tuple(table.primary_key.columns.keys()),
            (
                "scope",
                "subject_hash",
                "window_start"
            )
        )

        self.assertEqual(
            len(table.columns),
            5
        )

        self.assertEqual(
            len(table.constraints),
            6
        )

        self.assertEqual(
            len(table.foreign_keys),
            0
        )

        self.assertEqual(
            {index.name for index in table.indexes},
            {"ix_auth_rate_limits_expires_at"}
        )


# ==========================================
# 6. DATABASE STRUCTURE SUMMARY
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

        foreign_keys = len(
            table.foreign_key_constraints
        )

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

    print(
        "Registered Tables:",
        len(target_metadata.tables)
    )

    print("Total Columns:", total_columns)
    print("Total Constraints:", total_constraints)
    print("Total Foreign Keys:", total_foreign_keys)
    print("Total Explicit Indexes:", total_indexes)

    print(
        "Partial Unique Indexes:",
        len(EXPECTED_PARTIAL_UNIQUE_INDEXES)
    )

    print("Rate Limit Model Registered: YES")

    print("Model Registry Verification: PASSED")

    print("Metadata Ready for Migration Configuration: YES")

    print("Database Modifications: NONE")

    print("=" * 65)


# ==========================================
# 7. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print_database_summary()
