# DOCUFLOW AI - DUPLICATE MATCH DATABASE MODEL

import unittest

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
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
from ..services.duplicate_detector import DuplicateMatchType


# ==========================================
# 1. DUPLICATE MATCH DATABASE MODEL
# ==========================================

class DuplicateMatchRecord(Base):
    """Store a duplicate relationship between two documents."""

    __tablename__ = "duplicate_matches"

    __table_args__ = (

        # A document cannot be a duplicate of itself.
        CheckConstraint(
            "candidate_document_id != matched_document_id",
            name="different_documents"
        ),

        # Only actual duplicate categories may be stored.
        CheckConstraint(
            "strongest_match IN "
            "('exact_file', 'normalized_text', 'financial_identity')",
            name="valid_match_type"
        ),

        # Enforce duplicate detection priority.
        # At least one matching level must be true.
        CheckConstraint(
            "(strongest_match = 'exact_file' "
            "AND matches_file) "
            "OR "
            "(strongest_match = 'normalized_text' "
            "AND NOT matches_file AND matches_text) "
            "OR "
            "(strongest_match = 'financial_identity' "
            "AND NOT matches_file AND NOT matches_text "
            "AND matches_financial)",
            name="match_priority_consistency"
        ),

        # Support reverse duplicate lookups.
        Index(None, "matched_document_id"),
    )

    # Together these two IDs form a composite primary key.

    candidate_document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            Document.__table__.c.id,
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    matched_document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            Document.__table__.c.id,
            ondelete="CASCADE"
        ),
        primary_key=True
    )

    # Strongest detected duplicate category.

    strongest_match: Mapped[str] = mapped_column(
        String(30),
        nullable=False
    )

    # Store all matching levels independently.

    matches_file: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False
    )

    matches_text: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False
    )

    matches_financial: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    @property
    def matching_types(self) -> list[str]:
        """Return detected match types in priority order."""

        matches = []

        if self.matches_file:
            matches.append(
                DuplicateMatchType.EXACT_FILE.value
            )

        if self.matches_text:
            matches.append(
                DuplicateMatchType.NORMALIZED_TEXT.value
            )

        if self.matches_financial:
            matches.append(
                DuplicateMatchType.FINANCIAL_IDENTITY.value
            )

        return matches


# ==========================================
# 2. AUTOMATED MODEL TESTS
# ==========================================

class DuplicateMatchModelTests(unittest.TestCase):

    def setUp(self):
        self.table = DuplicateMatchRecord.__table__

    def test_table_name_and_schema(self):
        self.assertEqual(self.table.name, "duplicate_matches")
        self.assertEqual(self.table.schema, "docuflow")

    def test_composite_primary_key(self):

        self.assertEqual(
            list(self.table.primary_key.columns.keys()),
            [
                "candidate_document_id",
                "matched_document_id"
            ]
        )

        self.assertEqual(
            self.table.primary_key.name,
            "pk_duplicate_matches"
        )

    def test_document_foreign_keys(self):

        for name in (
            "candidate_document_id",
            "matched_document_id"
        ):
            with self.subTest(column=name):

                column = self.table.c[name]
                foreign_key = next(iter(column.foreign_keys))

                self.assertIsInstance(column.type, Uuid)
                self.assertFalse(column.nullable)

                self.assertEqual(
                    foreign_key.target_fullname,
                    "docuflow.documents.id"
                )

                self.assertEqual(
                    foreign_key.ondelete,
                    "CASCADE"
                )

    def test_match_flag_configuration(self):

        for name in (
            "matches_file",
            "matches_text",
            "matches_financial"
        ):
            with self.subTest(column=name):

                column = self.table.c[name]

                self.assertIsInstance(column.type, Boolean)
                self.assertFalse(column.nullable)

        self.assertFalse(
            self.table.c.strongest_match.nullable
        )

    def test_check_constraints(self):

        names = {
            constraint.name
            for constraint in self.table.constraints
            if isinstance(constraint, CheckConstraint)
        }

        self.assertEqual(
            names,
            {
                "ck_duplicate_matches_different_documents",
                "ck_duplicate_matches_valid_match_type",
                "ck_duplicate_matches_match_priority_consistency"
            }
        )

    def test_reverse_lookup_index(self):

        self.assertEqual(
            {index.name for index in self.table.indexes},
            {"ix_duplicate_matches_matched_document_id"}
        )

    def test_exact_file_match_object(self):

        record = DuplicateMatchRecord(
            candidate_document_id=uuid4(),
            matched_document_id=uuid4(),
            strongest_match="exact_file",
            matches_file=True,
            matches_text=True,
            matches_financial=True
        )

        self.assertEqual(
            record.strongest_match,
            "exact_file"
        )

        self.assertEqual(
            record.matching_types,
            [
                "exact_file",
                "normalized_text",
                "financial_identity"
            ]
        )

    def test_normalized_text_match_object(self):

        record = DuplicateMatchRecord(
            candidate_document_id=uuid4(),
            matched_document_id=uuid4(),
            strongest_match="normalized_text",
            matches_file=False,
            matches_text=True,
            matches_financial=True
        )

        self.assertEqual(
            record.matching_types,
            ["normalized_text", "financial_identity"]
        )

    def test_financial_identity_match_object(self):

        record = DuplicateMatchRecord(
            candidate_document_id=uuid4(),
            matched_document_id=uuid4(),
            strongest_match="financial_identity",
            matches_file=False,
            matches_text=False,
            matches_financial=True
        )

        self.assertEqual(
            record.matching_types,
            ["financial_identity"]
        )

    def test_timestamp_configuration(self):

        column = self.table.c.created_at

        self.assertTrue(column.type.timezone)
        self.assertFalse(column.nullable)
        self.assertIsNotNone(column.server_default)

    def test_shared_metadata_registration(self):

        self.assertIs(
            Base.metadata.tables[
                "docuflow.duplicate_matches"
            ],
            self.table
        )

    def test_postgresql_sql_generation(self):

        ddl = str(
            CreateTable(self.table).compile(
                dialect=postgresql.dialect()
            )
        )

        expected = (
            "CREATE TABLE docuflow.duplicate_matches",
            "candidate_document_id UUID NOT NULL",
            "matched_document_id UUID NOT NULL",
            "matches_file BOOLEAN NOT NULL",
            "matches_text BOOLEAN NOT NULL",
            "matches_financial BOOLEAN NOT NULL",
            "PRIMARY KEY (candidate_document_id, matched_document_id)",
            "REFERENCES docuflow.documents",
            "ON DELETE CASCADE",
            "ck_duplicate_matches_different_documents",
            "ck_duplicate_matches_match_priority_consistency",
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
    print("DOCUFLOW AI - DUPLICATE MATCH MODEL TEST")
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
            DuplicateMatchRecord.__table__
        ).compile(
            dialect=postgresql.dialect()
        )
    )

    print("Duplicate Match Model Verification: PASSED")
    print("Database Tables Created: NO")
    print("=" * 65)
