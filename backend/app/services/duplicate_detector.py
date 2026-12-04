# DOCUFLOW AI - DUPLICATE COMPARISON ENGINE

import unittest

from enum import Enum
from typing import Annotated, Iterable

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError
)

from .text_hasher import NORMALIZATION_VERSION
from .financial_identity import IDENTITY_VERSION


# ==========================================
# 1. DATA TYPES
# ==========================================

# Every SHA-256 hash must contain exactly
# 64 lowercase hexadecimal characters.

SHA256Hash = Annotated[
    str,
    Field(pattern=r"^[0-9a-f]{64}$")
]

NonEmptyText = Annotated[
    str,
    Field(min_length=1)
]


class DuplicateMatchType(str, Enum):
    EXACT_FILE = "exact_file"
    NORMALIZED_TEXT = "normalized_text"
    FINANCIAL_IDENTITY = "financial_identity"
    NO_MATCH = "no_match"


MATCH_PRIORITY = {
    DuplicateMatchType.EXACT_FILE: 1,
    DuplicateMatchType.NORMALIZED_TEXT: 2,
    DuplicateMatchType.FINANCIAL_IDENTITY: 3,
    DuplicateMatchType.NO_MATCH: 4
}


# ==========================================
# 2. DOCUMENT FINGERPRINT RECORD
# ==========================================

class DocumentFingerprint(BaseModel):
    """Fingerprints associated with a document."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True
    )

    document_id: NonEmptyText

    scope_id: NonEmptyText

    file_hash: SHA256Hash

    text_hash: SHA256Hash | None = None

    financial_fingerprint: SHA256Hash | None = None

    text_normalization_version: NonEmptyText = (
        NORMALIZATION_VERSION
    )

    financial_identity_version: NonEmptyText = (
        IDENTITY_VERSION
    )


# ==========================================
# 3. DUPLICATE RESULT SCHEMAS
# ==========================================

class DuplicateMatch(BaseModel):
    """Matching evidence for one existing document."""

    matched_document_id: str

    strongest_match: DuplicateMatchType

    matching_types: list[DuplicateMatchType]


class DuplicateDetectionResult(BaseModel):
    """Complete duplicate comparison result."""

    document_id: str

    strongest_match: DuplicateMatchType

    duplicate_detected: bool

    matches: list[DuplicateMatch]

    documents_compared: int


# ==========================================
# 4. DUPLICATE DETECTION SERVICE
# ==========================================

class DuplicateDetector:

    def compare(
        self,
        candidate: DocumentFingerprint,
        existing: DocumentFingerprint
    ) -> DuplicateMatch | None:

        """Compare two document fingerprint records."""

        # Never compare across account scopes.

        if candidate.scope_id != existing.scope_id:
            return None

        # A document must not match itself.

        if candidate.document_id == existing.document_id:
            return None

        matching_types = []

        # LEVEL 1: Exact file hash comparison.

        if candidate.file_hash == existing.file_hash:

            matching_types.append(
                DuplicateMatchType.EXACT_FILE
            )

        # LEVEL 2: Normalized text comparison.
        # Only compare compatible normalization versions.

        if (
            candidate.text_hash is not None
            and existing.text_hash is not None
            and candidate.text_normalization_version
            == existing.text_normalization_version
            and candidate.text_hash == existing.text_hash
        ):

            matching_types.append(
                DuplicateMatchType.NORMALIZED_TEXT
            )

        # LEVEL 3: Financial identity comparison.
        # Missing fingerprints must never count as matches.

        if (
            candidate.financial_fingerprint is not None
            and existing.financial_fingerprint is not None
            and candidate.financial_identity_version
            == existing.financial_identity_version
            and candidate.financial_fingerprint
            == existing.financial_fingerprint
        ):

            matching_types.append(
                DuplicateMatchType.FINANCIAL_IDENTITY
            )

        if not matching_types:
            return None

        strongest_match = min(
            matching_types,
            key=lambda match: MATCH_PRIORITY[match]
        )

        return DuplicateMatch(
            matched_document_id=existing.document_id,
            strongest_match=strongest_match,
            matching_types=matching_types
        )

    def detect(
        self,
        candidate: DocumentFingerprint,
        existing_documents: Iterable[DocumentFingerprint]
    ) -> DuplicateDetectionResult:

        """Find duplicate candidates among supplied records."""

        matches = []
        documents_compared = 0

        seen_ids = set()

        for existing in existing_documents:

            if existing.scope_id != candidate.scope_id:
                continue

            if existing.document_id == candidate.document_id:
                continue

            # Existing records should have unique IDs.
            # Reject inconsistent input rather than silently
            # processing the same document twice.

            if existing.document_id in seen_ids:
                raise ValueError(
                    "Duplicate document ID in comparison records."
                )

            seen_ids.add(existing.document_id)

            documents_compared += 1

            match = self.compare(candidate, existing)

            if match is not None:
                matches.append(match)

        # Sort strongest matches first.
        # Document ID provides deterministic tie-breaking.

        matches.sort(
            key=lambda match: (
                MATCH_PRIORITY[match.strongest_match],
                match.matched_document_id
            )
        )

        strongest_match = (
            matches[0].strongest_match
            if matches
            else DuplicateMatchType.NO_MATCH
        )

        return DuplicateDetectionResult(
            document_id=candidate.document_id,
            strongest_match=strongest_match,
            duplicate_detected=bool(matches),
            matches=matches,
            documents_compared=documents_compared
        )


# ==========================================
# 5. AUTOMATED TESTS
# ==========================================

class DuplicateDetectorTests(unittest.TestCase):

    def setUp(self):

        self.detector = DuplicateDetector()

        # Synthetic fingerprints for controlled tests.

        self.candidate = DocumentFingerprint(
            document_id="DOC-NEW",
            scope_id="ACCOUNT-001",
            file_hash="a" * 64,
            text_hash="b" * 64,
            financial_fingerprint="c" * 64
        )

    def existing(self, **updates):

        data = {
            "document_id": "DOC-OLD",
            "scope_id": "ACCOUNT-001",
            "file_hash": "d" * 64,
            "text_hash": "e" * 64,
            "financial_fingerprint": "f" * 64
        }

        data.update(updates)

        return DocumentFingerprint.model_validate(data)

    def detect(self, *documents):

        return self.detector.detect(
            self.candidate,
            documents
        )

    def test_exact_file_match(self):

        result = self.detect(
            self.existing(file_hash="a" * 64)
        )

        self.assertTrue(result.duplicate_detected)

        self.assertEqual(
            result.strongest_match,
            DuplicateMatchType.EXACT_FILE
        )

    def test_normalized_text_match(self):

        result = self.detect(
            self.existing(text_hash="b" * 64)
        )

        self.assertEqual(
            result.strongest_match,
            DuplicateMatchType.NORMALIZED_TEXT
        )

    def test_financial_identity_match(self):

        result = self.detect(
            self.existing(financial_fingerprint="c" * 64)
        )

        self.assertEqual(
            result.strongest_match,
            DuplicateMatchType.FINANCIAL_IDENTITY
        )

    def test_no_match(self):

        result = self.detect(self.existing())

        self.assertFalse(result.duplicate_detected)

        self.assertEqual(
            result.strongest_match,
            DuplicateMatchType.NO_MATCH
        )

        self.assertEqual(result.matches, [])
        self.assertEqual(result.documents_compared, 1)

    def test_all_matching_evidence_preserved(self):

        result = self.detect(
            self.existing(
                file_hash="a" * 64,
                text_hash="b" * 64,
                financial_fingerprint="c" * 64
            )
        )

        self.assertEqual(
            result.strongest_match,
            DuplicateMatchType.EXACT_FILE
        )

        self.assertEqual(
            result.matches[0].matching_types,
            [
                DuplicateMatchType.EXACT_FILE,
                DuplicateMatchType.NORMALIZED_TEXT,
                DuplicateMatchType.FINANCIAL_IDENTITY
            ]
        )

    def test_multiple_documents_sorted_by_priority(self):

        result = self.detect(
            self.existing(
                document_id="DOC-1",
                financial_fingerprint="c" * 64
            ),
            self.existing(
                document_id="DOC-2",
                file_hash="a" * 64
            ),
            self.existing(
                document_id="DOC-3",
                text_hash="b" * 64
            )
        )

        self.assertEqual(
            [
                match.matched_document_id
                for match in result.matches
            ],
            ["DOC-2", "DOC-3", "DOC-1"]
        )

        self.assertEqual(result.documents_compared, 3)

    def test_missing_fingerprints_do_not_match(self):

        candidate = DocumentFingerprint(
            document_id="DOC-NEW",
            scope_id="ACCOUNT-001",
            file_hash="a" * 64
        )

        existing = self.existing(
            text_hash=None,
            financial_fingerprint=None
        )

        result = self.detector.detect(
            candidate,
            [existing]
        )

        self.assertFalse(result.duplicate_detected)

    def test_cross_account_isolation(self):

        result = self.detect(
            self.existing(
                scope_id="ACCOUNT-002",
                file_hash="a" * 64,
                text_hash="b" * 64,
                financial_fingerprint="c" * 64
            )
        )

        self.assertFalse(result.duplicate_detected)
        self.assertEqual(result.documents_compared, 0)

    def test_self_comparison_excluded(self):

        result = self.detect(self.candidate)

        self.assertFalse(result.duplicate_detected)
        self.assertEqual(result.documents_compared, 0)

    def test_incompatible_text_versions(self):

        result = self.detect(
            self.existing(
                text_hash="b" * 64,
                text_normalization_version="2.0"
            )
        )

        self.assertFalse(result.duplicate_detected)

    def test_incompatible_financial_versions(self):

        result = self.detect(
            self.existing(
                financial_fingerprint="c" * 64,
                financial_identity_version="2.0"
            )
        )

        self.assertFalse(result.duplicate_detected)

    def test_file_match_independent_of_versions(self):

        result = self.detect(
            self.existing(
                file_hash="a" * 64,
                text_normalization_version="2.0",
                financial_identity_version="2.0"
            )
        )

        self.assertEqual(
            result.strongest_match,
            DuplicateMatchType.EXACT_FILE
        )

    def test_empty_document_collection(self):

        result = self.detect()

        self.assertFalse(result.duplicate_detected)
        self.assertEqual(result.documents_compared, 0)

    def test_invalid_hash_rejection(self):

        with self.assertRaises(ValidationError):

            self.existing(file_hash="invalid-hash")

    def test_duplicate_record_id_rejection(self):

        with self.assertRaisesRegex(
            ValueError,
            "Duplicate document ID"
        ):

            self.detect(
                self.existing(),
                self.existing(file_hash="a" * 64)
            )

    def test_deterministic_tie_breaking(self):

        result = self.detect(
            self.existing(
                document_id="DOC-Z",
                file_hash="a" * 64
            ),
            self.existing(
                document_id="DOC-A",
                file_hash="a" * 64
            )
        )

        self.assertEqual(
            [
                match.matched_document_id
                for match in result.matches
            ],
            ["DOC-A", "DOC-Z"]
        )


# ==========================================
# 6. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DUPLICATE DETECTOR TEST")
    print("=" * 65, flush=True)

    unittest.main(verbosity=2)
