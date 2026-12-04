# DOCUFLOW AI - DUPLICATE REVIEW POLICY

import unittest

from enum import Enum

from pydantic import BaseModel, ConfigDict

from .duplicate_detector import (
    DocumentFingerprint,
    DuplicateDetector,
    DuplicateDetectionResult,
    DuplicateMatchType
)


# ==========================================
# 1. REVIEW ACTIONS
# ==========================================

class DuplicateReviewAction(str, Enum):

    CONTINUE_PROCESSING = "continue_processing"

    HOLD_EXACT_DUPLICATE = "hold_exact_duplicate"

    MANUAL_REVIEW = "manual_review"


# ==========================================
# 2. REVIEW RESULT SCHEMA
# ==========================================

class DuplicateReviewResult(BaseModel):

    model_config = ConfigDict(extra="forbid")

    document_id: str

    action: DuplicateReviewAction

    strongest_match: DuplicateMatchType

    requires_review: bool

    block_automatic_registration: bool

    matched_document_ids: list[str]

    review_reasons: list[str]


# ==========================================
# 3. DUPLICATE REVIEW POLICY
# ==========================================

class DuplicateReviewPolicy:

    def evaluate(
        self,
        detection: DuplicateDetectionResult
    ) -> DuplicateReviewResult:
        """
        Convert duplicate matching evidence into
        a conservative application decision.

        This policy does not delete documents,
        approve payments or write database records.
        """

        strongest_match = detection.strongest_match

        matched_ids = [
            match.matched_document_id
            for match in detection.matches
        ]

        # Reject inconsistent detection results.
        if detection.duplicate_detected != bool(matched_ids):
            raise ValueError(
                "Inconsistent duplicate detection result."
            )

        if (
            (strongest_match == DuplicateMatchType.NO_MATCH)
            != (not matched_ids)
        ):
            raise ValueError(
                "Inconsistent duplicate match type."
            )

        # LEVEL 1: Exact file duplicate.
        if strongest_match == DuplicateMatchType.EXACT_FILE:

            action = DuplicateReviewAction.HOLD_EXACT_DUPLICATE

            reasons = [
                "An existing document has the same SHA-256 "
                "file fingerprint. Hold automatic registration."
            ]

        # LEVEL 2: Matching normalized text.
        elif strongest_match == DuplicateMatchType.NORMALIZED_TEXT:

            action = DuplicateReviewAction.MANUAL_REVIEW

            reasons = [
                "An existing document has matching normalized "
                "text. Manual duplicate verification is required."
            ]

        # LEVEL 3: Matching financial identity.
        elif strongest_match == DuplicateMatchType.FINANCIAL_IDENTITY:

            action = DuplicateReviewAction.MANUAL_REVIEW

            reasons = [
                "An existing document has matching financial "
                "identity fields. Manual verification is required."
            ]

        # No duplicate match in the supplied records.
        else:

            action = DuplicateReviewAction.CONTINUE_PROCESSING

            reasons = []

        requires_review = (
            action != DuplicateReviewAction.CONTINUE_PROCESSING
        )

        return DuplicateReviewResult(
            document_id=detection.document_id,
            action=action,
            strongest_match=strongest_match,
            requires_review=requires_review,
            block_automatic_registration=requires_review,
            matched_document_ids=matched_ids,
            review_reasons=reasons
        )


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

class DuplicateReviewPolicyTests(unittest.TestCase):

    def setUp(self):

        self.detector = DuplicateDetector()
        self.policy = DuplicateReviewPolicy()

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

    def evaluate(self, *existing_documents):

        detection = self.detector.detect(
            self.candidate,
            existing_documents
        )

        return self.policy.evaluate(detection)

    def assert_review_required(self, result):

        self.assertTrue(result.requires_review)

        self.assertTrue(
            result.block_automatic_registration
        )

        self.assertTrue(result.review_reasons)

    def test_exact_file_duplicate(self):

        result = self.evaluate(
            self.existing(file_hash="a" * 64)
        )

        self.assertEqual(
            result.action,
            DuplicateReviewAction.HOLD_EXACT_DUPLICATE
        )

        self.assertEqual(
            result.matched_document_ids,
            ["DOC-OLD"]
        )

        self.assert_review_required(result)

    def test_normalized_text_duplicate(self):

        result = self.evaluate(
            self.existing(text_hash="b" * 64)
        )

        self.assertEqual(
            result.action,
            DuplicateReviewAction.MANUAL_REVIEW
        )

        self.assert_review_required(result)

    def test_financial_identity_duplicate(self):

        result = self.evaluate(
            self.existing(financial_fingerprint="c" * 64)
        )

        self.assertEqual(
            result.action,
            DuplicateReviewAction.MANUAL_REVIEW
        )

        self.assert_review_required(result)

    def test_no_duplicate_match(self):

        result = self.evaluate(self.existing())

        self.assertEqual(
            result.action,
            DuplicateReviewAction.CONTINUE_PROCESSING
        )

        self.assertFalse(result.requires_review)

        self.assertFalse(
            result.block_automatic_registration
        )

        self.assertEqual(result.matched_document_ids, [])
        self.assertEqual(result.review_reasons, [])

    def test_empty_existing_collection(self):

        result = self.evaluate()

        self.assertEqual(
            result.action,
            DuplicateReviewAction.CONTINUE_PROCESSING
        )

        self.assertFalse(result.requires_review)

    def test_multiple_duplicate_matches(self):

        result = self.evaluate(
            self.existing(
                document_id="DOC-001",
                financial_fingerprint="c" * 64
            ),
            self.existing(
                document_id="DOC-002",
                file_hash="a" * 64
            ),
            self.existing(
                document_id="DOC-003",
                text_hash="b" * 64
            )
        )

        self.assertEqual(
            result.action,
            DuplicateReviewAction.HOLD_EXACT_DUPLICATE
        )

        self.assertEqual(
            result.matched_document_ids,
            ["DOC-002", "DOC-003", "DOC-001"]
        )

        self.assert_review_required(result)

    def test_cross_account_duplicate_excluded(self):

        result = self.evaluate(
            self.existing(
                scope_id="ACCOUNT-002",
                file_hash="a" * 64
            )
        )

        self.assertFalse(result.requires_review)

        self.assertEqual(result.matched_document_ids, [])

    def test_inconsistent_detection_rejected(self):

        detection = DuplicateDetectionResult(
            document_id="DOC-NEW",
            strongest_match=DuplicateMatchType.EXACT_FILE,
            duplicate_detected=True,
            matches=[],
            documents_compared=1
        )

        with self.assertRaises(ValueError):

            self.policy.evaluate(detection)

    def test_inconsistent_match_type_rejected(self):

        detection = self.detector.detect(
            self.candidate,
            [self.existing(file_hash="a" * 64)]
        )

        inconsistent = detection.model_copy(
            update={
                "strongest_match": DuplicateMatchType.NO_MATCH
            }
        )

        with self.assertRaises(ValueError):

            self.policy.evaluate(inconsistent)


# ==========================================
# 5. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DUPLICATE REVIEW POLICY TEST")
    print("=" * 65, flush=True)

    unittest.main(verbosity=2)
