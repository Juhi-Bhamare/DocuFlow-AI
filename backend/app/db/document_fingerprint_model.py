# DOCUFLOW AI - DOCUMENT FINGERPRINT DATABASE MODEL

import unittest

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func
)

from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from .base import Base
from .document_model import Document

from ..services.text_hasher import NORMALIZATION_VERSION
from ..services.financial_identity import IDENTITY_VERSION


# ==========================================
# 1. DOCUMENT FINGERPRINT DATABASE MODEL
# ==========================================

class DocumentFingerprintRecord(Base):
    """Store the three document duplicate detection hashes."""

    __tablename__ = "document_fingerprints"

    __table_args__ = (

        # Validate SHA-256 hash formats.

        CheckConstraint(
            "file_hash ~ '^[0-9a-f]{64}$'",
            name="valid_file_hash"
        ),

        CheckConstraint(
            "text_hash IS NULL OR "
            "text_hash ~ '^[0-9a-f]{64}$'",
            name="valid_text_hash"
        ),

        CheckConstraint(
            "financial_fingerprint IS NULL OR "
            "financial_fingerprint ~ '^[0-9a-f]{64}$'",
            name="valid_financial_fingerprint"
        ),

        # Algorithm versions must not be empty.

        CheckConstraint(
            "char_length(btrim(text_normalization_version)) > 0",
            name="valid_text_version"
        ),

        CheckConstraint(
            "char_length(btrim(financial_identity_version)) > 0",
            name="valid_financial_version"
        ),

        # Non-unique indexes support duplicate searches.
        # Multiple documents may have matching fingerprints.

        Index(None, "file_hash"),

        Index(
            None,
            "text_hash",
            "text_normalization_version"
        ),

        Index(
            None,
            "financial_fingerprint",
            "financial_identity_version"
        ),
    )

    # One fingerprint record per document.
    # Ownership is inherited through the document.

    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            Document.__table__.c.id,
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    # Level 1: Exact file fingerprint.

    file_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False
    )

    # Level 2: Normalized text fingerprint.

    text_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True
    )

    # Level 3: Financial identity fingerprint.

    financial_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True
    )

    # Store the algorithm versions used to produce
    # the fingerprints.

    text_normalization_version: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=NORMALIZATION_VERSION,
        server_default=NORMALIZATION_VERSION
    )

    financial_identity_version: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=IDENTITY_VERSION,
        server_default=IDENTITY_VERSION
    )

    # Record creation timestamp.

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )


# ==========================================
# 2. AUTOMATED MODEL TESTS
# ==========================================

class DocumentFingerprintModelTests(unittest.TestCase):

    def setUp(self):
        self.table = DocumentFingerprintRecord.__table__

    def test_table_name_and_schema(self):

        self.assertEqual(
            self.table.name,
            "document_fingerprints"
        )

        self.assertEqual(
            self.table.schema,
            "docuflow"
        )

    def test_primary_key_and_foreign_key(self):

        column = self.table.c.document_id

        self.assertTrue(column.primary_key)
        self.assertFalse(column.nullable)
        self.assertIsInstance(column.type, Uuid)

        self.assertEqual(
            self.table.primary_key.name,
            "pk_document_fingerprints"
        )

        foreign_key = next(iter(column.foreign_keys))

        self.assertEqual(
            foreign_key.target_fullname,
            "docuflow.documents.id"
        )

        self.assertEqual(
            foreign_key.ondelete,
            "CASCADE"
        )

    def test_hash_column_configuration(self):

        expected = {
            "file_hash": False,
            "text_hash": True,
            "financial_fingerprint": True
        }

        for name, nullable in expected.items():

            with self.subTest(column=name):

                column = self.table.c[name]

                self.assertIsInstance(column.type, String)
                self.assertEqual(column.type.length, 64)
                self.assertEqual(column.nullable, nullable)

    def test_hash_and_version_constraints(self):

        names = {
            constraint.name
            for constraint in self.table.constraints
            if isinstance(constraint, CheckConstraint)
        }

        expected = {
            "ck_document_fingerprints_valid_file_hash",
            "ck_document_fingerprints_valid_text_hash",
            "ck_document_fingerprints_valid_financial_fingerprint",
            "ck_document_fingerprints_valid_text_version",
            "ck_document_fingerprints_valid_financial_version"
        }

        self.assertEqual(names, expected)

    def test_duplicate_search_indexes(self):

        expected = {
            ("file_hash",),
            ("text_hash", "text_normalization_version"),
            (
                "financial_fingerprint",
                "financial_identity_version"
            )
        }

        actual = {
            tuple(index.columns.keys())
            for index in self.table.indexes
        }

        self.assertEqual(actual, expected)

        # Matching hashes must be allowed.
        for index in self.table.indexes:
            self.assertFalse(index.unique)

    def test_algorithm_version_defaults(self):

        expected = {
            "text_normalization_version": NORMALIZATION_VERSION,
            "financial_identity_version": IDENTITY_VERSION
        }

        for name, version in expected.items():

            with self.subTest(column=name):

                column = self.table.c[name]

                self.assertFalse(column.nullable)
                self.assertEqual(column.default.arg, version)

                self.assertEqual(
                    str(column.server_default.arg),
                    version
                )

    def test_timestamp_configuration(self):

        column = self.table.c.created_at

        self.assertTrue(column.type.timezone)
        self.assertFalse(column.nullable)
        self.assertIsNotNone(column.server_default)

    def test_fingerprint_object_creation(self):

        document_id = uuid4()

        fingerprint = DocumentFingerprintRecord(
            document_id=document_id,
            file_hash="a" * 64,
            text_hash="b" * 64,
            financial_fingerprint="c" * 64
        )

        self.assertEqual(
            fingerprint.document_id,
            document_id
        )

        self.assertEqual(fingerprint.file_hash, "a" * 64)
        self.assertEqual(fingerprint.text_hash, "b" * 64)

        self.assertEqual(
            fingerprint.financial_fingerprint,
            "c" * 64
        )

    def test_optional_fingerprints(self):

        fingerprint = DocumentFingerprintRecord(
            document_id=uuid4(),
            file_hash="a" * 64
        )

        self.assertIsNone(fingerprint.text_hash)

        self.assertIsNone(
            fingerprint.financial_fingerprint
        )

    def test_shared_metadata_registration(self):

        self.assertIs(
            Base.metadata.tables[
                "docuflow.document_fingerprints"
            ],
            self.table
        )

        self.assertIn(
            "docuflow.documents",
            Base.metadata.tables
        )

    def test_postgresql_sql_generation(self):

        ddl = str(
            CreateTable(self.table).compile(
                dialect=postgresql.dialect()
            )
        )

        expected = (
            "CREATE TABLE docuflow.document_fingerprints",
            "document_id UUID NOT NULL",
            "file_hash VARCHAR(64) NOT NULL",
            "REFERENCES docuflow.documents",
            "ON DELETE CASCADE",
            "^[0-9a-f]{64}$",
            "CONSTRAINT pk_document_fingerprints",
            "TIMESTAMP WITH TIME ZONE"
        )

        for value in expected:

            with self.subTest(sql=value):
                self.assertIn(value, ddl)


# ==========================================
# 3. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DOCUMENT FINGERPRINT MODEL TEST")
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
        CreateTable(
            DocumentFingerprintRecord.__table__
        ).compile(
            dialect=postgresql.dialect()
        )
    )

    print("Text Normalization Version:", NORMALIZATION_VERSION)
    print("Financial Identity Version:", IDENTITY_VERSION)

    print("\nDocument Fingerprint Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("=" * 65)
