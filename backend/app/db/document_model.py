# DOCUFLOW AI - DOCUMENT DATABASE MODEL

import unittest

from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text
)

from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from .base import Base
from .user_model import User


# ==========================================
# 1. DOCUMENT PROCESSING STATUS
# ==========================================

class DocumentStatus(str, Enum):

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    PROCESSED = "processed"
    REVIEW_REQUIRED = "review_required"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


# ==========================================
# 2. DOCUMENT DATABASE MODEL
# ==========================================

class Document(Base):
    """Persistent record of an uploaded document."""

    __tablename__ = "documents"

    __table_args__ = (

        CheckConstraint(
            "char_length(btrim(original_filename)) > 0",
            name="filename_nonblank"
        ),

        CheckConstraint(
            "char_length(btrim(storage_key)) > 0",
            name="storage_key_nonblank"
        ),

        CheckConstraint(
            "mime_type = 'application/pdf'",
            name="supported_mime_type"
        ),

        CheckConstraint(
            "file_size_bytes > 0 "
            "AND file_size_bytes <= 10485760",
            name="valid_file_size"
        ),

        CheckConstraint(
            "page_count IS NULL OR "
            "(page_count >= 1 AND page_count <= 20)",
            name="valid_page_count"
        ),

        CheckConstraint(
            "document_type IN "
            "('invoice', 'receipt', 'other', 'unknown')",
            name="valid_document_type"
        ),

        CheckConstraint(
            "status IN "
            "('uploaded', 'processing', 'processed', "
            "'review_required', 'unsupported', 'failed')",
            name="valid_status"
        ),

        CheckConstraint(
            "extraction_method IS NULL OR "
            "extraction_method IN "
            "('digital_text', 'ocr', 'hybrid')",
            name="valid_extraction_method"
        ),

        CheckConstraint(
            "status != 'review_required' OR requires_review",
            name="review_status_consistency"
        ),

        # Indexes support account-scoped document queries.

        Index(
            None,
            "user_id",
            "created_at"
        ),

        Index(
            None,
            "user_id",
            "status"
        ),
    )

    # Unique document identity.

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    # Every document must belong to an existing user.

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            User.__table__.c.id,
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    # Original file information.

    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    # Internal storage identifier, not a public URL.

    storage_key: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
        unique=True
    )

    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        server_default=text("'application/pdf'")
    )

    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False
    )

    # Page count is unknown until the PDF is inspected.

    page_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    # Document classification.

    document_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'unknown'")
    )

    # Current processing state.

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        server_default=text("'uploaded'")
    )

    # Digital text, OCR or hybrid extraction.

    extraction_method: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True
    )

    # Full extracted document text.

    extracted_text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    # Conservative default: require review until
    # the processing result has been evaluated.

    requires_review: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("true")
    )

    # Record timestamps.

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )


# ==========================================
# 3. AUTOMATED MODEL TESTS
# ==========================================

class DocumentModelTests(unittest.TestCase):

    def setUp(self):
        self.table = Document.__table__

    def test_table_name_and_schema(self):

        self.assertEqual(self.table.name, "documents")
        self.assertEqual(self.table.schema, "docuflow")

    def test_primary_key_configuration(self):

        self.assertTrue(self.table.c.id.primary_key)

        self.assertIsInstance(
            self.table.c.id.type,
            Uuid
        )

        self.assertTrue(
            self.table.c.id.default.is_callable
        )

        self.assertEqual(
            self.table.primary_key.name,
            "pk_documents"
        )

    def test_user_foreign_key(self):

        foreign_key = next(
            iter(self.table.c.user_id.foreign_keys)
        )

        self.assertEqual(
            foreign_key.target_fullname,
            "docuflow.users.id"
        )

        self.assertEqual(
            foreign_key.ondelete,
            "RESTRICT"
        )

        self.assertFalse(
            self.table.c.user_id.nullable
        )

    def test_required_file_information(self):

        for name in (
            "original_filename",
            "storage_key",
            "mime_type",
            "file_size_bytes"
        ):
            with self.subTest(column=name):

                self.assertFalse(
                    self.table.c[name].nullable
                )

    def test_storage_key_uniqueness(self):

        self.assertTrue(
            self.table.c.storage_key.unique
        )

    def test_file_size_and_page_count(self):

        self.assertIsInstance(
            self.table.c.file_size_bytes.type,
            BigInteger
        )

        self.assertIsInstance(
            self.table.c.page_count.type,
            Integer
        )

        self.assertTrue(
            self.table.c.page_count.nullable
        )

    def test_extracted_text_configuration(self):

        self.assertIsInstance(
            self.table.c.extracted_text.type,
            Text
        )

        self.assertTrue(
            self.table.c.extracted_text.nullable
        )

        self.assertTrue(
            self.table.c.extraction_method.nullable
        )

    def test_processing_status_values(self):

        expected = {
            "uploaded",
            "processing",
            "processed",
            "review_required",
            "unsupported",
            "failed"
        }

        self.assertEqual(
            {status.value for status in DocumentStatus},
            expected
        )

    def test_server_defaults(self):

        expected = {
            "mime_type": "'application/pdf'",
            "document_type": "'unknown'",
            "status": "'uploaded'",
            "requires_review": "true"
        }

        for name, value in expected.items():

            with self.subTest(column=name):

                self.assertEqual(
                    str(
                        self.table.c[name]
                        .server_default.arg
                    ),
                    value
                )

    def test_check_constraints(self):

        constraint_names = {
            constraint.name
            for constraint in self.table.constraints
            if isinstance(constraint, CheckConstraint)
        }

        expected = {
            "ck_documents_filename_nonblank",
            "ck_documents_storage_key_nonblank",
            "ck_documents_supported_mime_type",
            "ck_documents_valid_file_size",
            "ck_documents_valid_page_count",
            "ck_documents_valid_document_type",
            "ck_documents_valid_status",
            "ck_documents_valid_extraction_method",
            "ck_documents_review_status_consistency"
        }

        self.assertEqual(
            constraint_names,
            expected
        )

    def test_account_scoped_indexes(self):

        indexes = {
            index.name
            for index in self.table.indexes
        }

        self.assertEqual(
            indexes,
            {
                "ix_documents_user_id_created_at",
                "ix_documents_user_id_status"
            }
        )

    def test_timestamp_configuration(self):

        for name in ("created_at", "updated_at"):

            with self.subTest(column=name):

                column = self.table.c[name]

                self.assertTrue(column.type.timezone)

                self.assertIsNotNone(
                    column.server_default
                )

                self.assertFalse(column.nullable)

        self.assertIsNotNone(
            self.table.c.updated_at.onupdate
        )

    def test_document_object_creation(self):

        owner_id = uuid4()
        document_id = uuid4()

        document = Document(
            id=document_id,
            user_id=owner_id,
            original_filename="invoice.pdf",
            storage_key=f"documents/{document_id}.pdf",
            mime_type="application/pdf",
            file_size_bytes=2048,
            extracted_text="Invoice चालान पावती ₹",
            document_type="invoice",
            status=DocumentStatus.REVIEW_REQUIRED.value,
            requires_review=True
        )

        self.assertEqual(document.id, document_id)

        self.assertEqual(document.user_id, owner_id)

        self.assertEqual(
            document.original_filename,
            "invoice.pdf"
        )

        self.assertTrue(document.requires_review)

        self.assertIn("पावती", document.extracted_text)

    def test_shared_metadata_registration(self):

        self.assertIn(
            "docuflow.users",
            Base.metadata.tables
        )

        self.assertIn(
            "docuflow.documents",
            Base.metadata.tables
        )

        self.assertIs(
            Base.metadata.tables["docuflow.documents"],
            self.table
        )

    def test_postgresql_sql_generation(self):

        ddl = str(
            CreateTable(self.table).compile(
                dialect=postgresql.dialect()
            )
        )

        for expected in (
            "CREATE TABLE docuflow.documents",
            "UUID",
            "BIGINT",
            "REFERENCES docuflow.users",
            "ON DELETE RESTRICT",
            "TIMESTAMP WITH TIME ZONE",
            "CONSTRAINT pk_documents",
            "CONSTRAINT uq_documents_storage_key",
            "CONSTRAINT ck_documents_valid_status"
        ):
            with self.subTest(sql=expected):

                self.assertIn(expected, ddl)


# ==========================================
# 4. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DOCUMENT MODEL TEST")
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
        CreateTable(Document.__table__).compile(
            dialect=postgresql.dialect()
        )
    )

    print("Document Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("=" * 65)
