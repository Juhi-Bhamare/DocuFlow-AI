# DOCUFLOW AI - DUPLICATE-AWARE DOCUMENT PROCESSING

import time
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterable
from unittest.mock import Mock

from pydantic import BaseModel

from .file_hasher import FileHasher
from .text_hasher import TextHasher
from .financial_identity import FinancialIdentityService

from .duplicate_detector import (
    DocumentFingerprint,
    DuplicateDetector,
    DuplicateDetectionResult,
    DuplicateMatchType
)

from .duplicate_review_policy import (
    DuplicateReviewPolicy,
    DuplicateReviewResult
)

from .document_router import (
    DocumentRouter,
    DocumentRoutingResult,
    ProcessingRoute
)


# ==========================================
# 1. PROCESSING RESULT
# ==========================================

class DuplicateAwareProcessingError(Exception):
    """Raised when duplicate-aware processing cannot continue."""


class DuplicateAwareProcessingResult(BaseModel):

    fingerprint: DocumentFingerprint

    duplicate_detection: DuplicateDetectionResult

    duplicate_review: DuplicateReviewResult

    processing_result: DocumentRoutingResult | None = None

    processing_skipped: bool

    requires_review: bool

    block_automatic_registration: bool

    review_reasons: list[str]

    total_processing_time_seconds: float


# ==========================================
# 2. DUPLICATE-AWARE PIPELINE
# ==========================================

class DuplicateAwarePipeline:

    def __init__(
        self,
        router: DocumentRouter | None = None
    ):

        self.router = (
            router if router is not None else DocumentRouter()
        )

        self.file_hasher = FileHasher()
        self.text_hasher = TextHasher()
        self.identity_service = FinancialIdentityService()
        self.detector = DuplicateDetector()
        self.review_policy = DuplicateReviewPolicy()

    def build_result(
        self,
        fingerprint: DocumentFingerprint,
        detection: DuplicateDetectionResult,
        processing: DocumentRoutingResult | None,
        start_time: float
    ) -> DuplicateAwareProcessingResult:

        duplicate_review = self.review_policy.evaluate(
            detection
        )

        reasons = [
            f"Duplicate: {reason}"
            for reason in duplicate_review.review_reasons
        ]

        # Preserve all existing document processing warnings.
        if processing is not None:

            reasons.extend(processing.review_reasons)

            if processing.requires_review and not processing.review_reasons:
                reasons.append(
                    "Document processing requested manual review."
                )

        reasons = list(dict.fromkeys(reasons))

        requires_review = bool(
            reasons
            or duplicate_review.requires_review
            or (
                processing is not None
                and processing.requires_review
            )
        )

        return DuplicateAwareProcessingResult(
            fingerprint=fingerprint,
            duplicate_detection=detection,
            duplicate_review=duplicate_review,
            processing_result=processing,
            processing_skipped=processing is None,
            requires_review=requires_review,
            block_automatic_registration=requires_review,
            review_reasons=reasons,
            total_processing_time_seconds=round(
                time.perf_counter() - start_time, 6
            )
        )

    def process(
        self,
        file_path: str | Path,
        document_id: str,
        scope_id: str,
        existing_documents: Iterable[DocumentFingerprint],
        language: str = "eng"
    ) -> DuplicateAwareProcessingResult:

        start_time = time.perf_counter()

        # Materialize the supplied records once.
        # Both detection stages use the same collection.
        existing_documents = tuple(existing_documents)

        # ----------------------------------
        # STAGE 1: Exact file fingerprint
        # ----------------------------------

        file_hash = self.file_hasher.calculate_hash(file_path)

        fingerprint = DocumentFingerprint(
            document_id=document_id,
            scope_id=scope_id,
            file_hash=file_hash
        )

        # A new upload must have a new document ID.
        for existing in existing_documents:

            if (
                existing.scope_id == fingerprint.scope_id
                and existing.document_id == fingerprint.document_id
            ):
                raise DuplicateAwareProcessingError(
                    "Document ID already exists in this scope."
                )

        initial_detection = self.detector.detect(
            fingerprint,
            existing_documents
        )

        # Stop before OCR or AI inference when the
        # original file already exists.

        if (
            initial_detection.strongest_match
            == DuplicateMatchType.EXACT_FILE
        ):
            return self.build_result(
                fingerprint,
                initial_detection,
                processing=None,
                start_time=start_time
            )

        # ----------------------------------
        # STAGE 2: Normal document processing
        # ----------------------------------

        processing = self.router.process(
            file_path,
            language=language
        )

        # Check whether the source file changed during
        # processing. Never register inconsistent hashes.

        if self.file_hasher.calculate_hash(file_path) != file_hash:
            raise DuplicateAwareProcessingError(
                "Source file changed during processing."
            )

        # ----------------------------------
        # STAGE 3: Normalized text fingerprint
        # ----------------------------------

        # Use page text rather than full_text because
        # full_text contains generated page markers.

        source_text = "\n".join(
            page.text
            for page in processing.document.pages
        )

        text_hash = self.text_hasher.calculate_hash(
            source_text
        )

        # ----------------------------------
        # STAGE 4: Financial identity
        # ----------------------------------

        financial_fingerprint = None

        if (
            processing.route == ProcessingRoute.INVOICE
            and processing.invoice_result is not None
        ):

            financial_fingerprint = (
                self.identity_service.calculate_fingerprint(
                    processing.invoice_result.invoice
                )
            )

        elif (
            processing.route == ProcessingRoute.RECEIPT
            and processing.receipt_result is not None
        ):

            financial_fingerprint = (
                self.identity_service.calculate_fingerprint(
                    processing.receipt_result.receipt
                )
            )

        # Unsupported and unknown documents do not
        # receive financial identity fingerprints.

        fingerprint = DocumentFingerprint(
            document_id=fingerprint.document_id,
            scope_id=fingerprint.scope_id,
            file_hash=file_hash,
            text_hash=text_hash,
            financial_fingerprint=financial_fingerprint
        )

        # ----------------------------------
        # STAGE 5: Complete duplicate detection
        # ----------------------------------

        final_detection = self.detector.detect(
            fingerprint,
            existing_documents
        )

        return self.build_result(
            fingerprint,
            final_detection,
            processing,
            start_time
        )


# ==========================================
# 3. AUTOMATED TESTS
# ==========================================

class DuplicateAwarePipelineTests(unittest.TestCase):

    def setUp(self):

        from ..schemas.invoice import InvoiceData

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = Path(self.temp.name) / "invoice.pdf"

        # Synthetic bytes for hashing tests.
        # Actual PDF processing is mocked in this suite.
        self.path.write_bytes(b"synthetic invoice file")

        self.text = (
            "INVOICE\n"
            "Invoice Number: INV-101\n"
            "Vendor: ABC Technologies\n"
            "Total Amount: 1180.00"
        )

        self.invoice = InvoiceData.model_validate({
            "invoice_number": "INV-101",
            "vendor_name": "ABC Technologies",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "1000.00",
            "tax": "180.00",
            "total": "1180.00"
        })

        self.router = Mock(spec=DocumentRouter)

        self.pipeline = DuplicateAwarePipeline(
            router=self.router
        )

        self.router.process.return_value = self.make_result()

    def make_result(
        self,
        route=ProcessingRoute.INVOICE,
        requires_review=False,
        reasons=None,
        invoice=None
    ):

        from ..schemas.document_classification import (
            DocumentClassification,
            DocumentType
        )

        from .hybrid_pdf_extractor import (
            HybridPDFExtractionResult,
            HybridPDFPageResult,
            ExtractionMethod
        )

        from .invoice_pipeline import InvoiceProcessingResult
        from .financial_validator import FinancialValidator

        reasons = reasons or []

        page = HybridPDFPageResult(
            page_number=1,
            extraction_method=ExtractionMethod.DIGITAL_TEXT,
            text=self.text,
            character_count=len(self.text),
            ocr_result=None,
            requires_review=False,
            review_reasons=[]
        )

        document = HybridPDFExtractionResult(
            filename="invoice.pdf",
            file_size_bytes=self.path.stat().st_size,
            page_count=1,
            extraction_method=ExtractionMethod.DIGITAL_TEXT,
            pages=[page],
            full_text=f"[PAGE 1]\n{self.text}",
            total_characters=len(self.text),
            digital_page_count=1,
            ocr_page_count=0,
            digital_page_numbers=[1],
            ocr_page_numbers=[],
            ocr_language=None,
            mean_ocr_page_confidence=None,
            total_ocr_time_seconds=0.0,
            requires_review=False,
            review_reasons=[],
            processing_time_seconds=0.0
        )

        invoice_result = None

        if route == ProcessingRoute.INVOICE:

            invoice = invoice if invoice is not None else self.invoice

            invoice_result = InvoiceProcessingResult(
                invoice=invoice,
                financial_validation=FinancialValidator().validate(
                    invoice
                ),
                requires_review=requires_review,
                review_reasons=reasons,
                metadata={},
                total_processing_time_seconds=0.0
            )

        document_type = (
            DocumentType.INVOICE
            if route == ProcessingRoute.INVOICE
            else DocumentType.OTHER
        )

        return DocumentRoutingResult(
            document=document,
            classification=DocumentClassification(
                document_type=document_type,
                reason="Synthetic test classification.",
                evidence=["INVOICE"]
            ),
            classification_metadata={},
            route=route,
            invoice_result=invoice_result,
            receipt_result=None,
            requires_review=requires_review,
            review_reasons=reasons,
            total_processing_time_seconds=0.0
        )

    def existing(self, **updates):

        data = {
            "document_id": "DOC-OLD",
            "scope_id": "ACCOUNT-001",
            "file_hash": "a" * 64,
            "text_hash": "b" * 64,
            "financial_fingerprint": "c" * 64
        }

        data.update(updates)

        return DocumentFingerprint.model_validate(data)

    def process(self, *existing_documents):

        return self.pipeline.process(
            file_path=self.path,
            document_id="DOC-NEW",
            scope_id="ACCOUNT-001",
            existing_documents=existing_documents
        )

    def test_new_document(self):

        result = self.process()

        self.assertFalse(result.processing_skipped)
        self.assertFalse(result.requires_review)
        self.assertFalse(result.block_automatic_registration)

        self.assertIsNotNone(result.fingerprint.text_hash)

        self.assertIsNotNone(
            result.fingerprint.financial_fingerprint
        )

        self.router.process.assert_called_once_with(
            self.path, language="eng"
        )

    def test_exact_duplicate_skips_processing(self):

        file_hash = self.pipeline.file_hasher.calculate_hash(
            self.path
        )

        result = self.process(
            self.existing(file_hash=file_hash)
        )

        self.assertTrue(result.processing_skipped)
        self.assertTrue(result.requires_review)
        self.assertTrue(result.block_automatic_registration)

        self.assertIsNone(result.processing_result)
        self.assertIsNone(result.fingerprint.text_hash)

        self.assertEqual(
            result.duplicate_detection.strongest_match,
            DuplicateMatchType.EXACT_FILE
        )

        self.router.process.assert_not_called()

    def test_normalized_text_duplicate(self):

        text_hash = self.pipeline.text_hasher.calculate_hash(
            self.text
        )

        result = self.process(
            self.existing(text_hash=text_hash)
        )

        self.assertFalse(result.processing_skipped)
        self.assertTrue(result.requires_review)
        self.assertTrue(result.block_automatic_registration)

        self.assertEqual(
            result.duplicate_detection.strongest_match,
            DuplicateMatchType.NORMALIZED_TEXT
        )

        self.router.process.assert_called_once()

    def test_financial_identity_duplicate(self):

        financial_hash = (
            self.pipeline.identity_service.calculate_fingerprint(
                self.invoice
            )
        )

        result = self.process(
            self.existing(
                financial_fingerprint=financial_hash
            )
        )

        self.assertEqual(
            result.duplicate_detection.strongest_match,
            DuplicateMatchType.FINANCIAL_IDENTITY
        )

        self.assertTrue(result.requires_review)
        self.assertTrue(result.block_automatic_registration)

    def test_cross_account_isolation(self):

        file_hash = self.pipeline.file_hasher.calculate_hash(
            self.path
        )

        result = self.process(
            self.existing(
                scope_id="ACCOUNT-002",
                file_hash=file_hash
            )
        )

        self.assertFalse(result.processing_skipped)

        self.assertFalse(
            result.duplicate_detection.duplicate_detected
        )

        self.assertEqual(
            result.duplicate_detection.documents_compared, 0
        )

    def test_processing_warning_preservation(self):

        self.router.process.return_value = self.make_result(
            requires_review=True,
            reasons=["Simulated financial warning."]
        )

        result = self.process()

        self.assertFalse(
            result.duplicate_detection.duplicate_detected
        )

        self.assertTrue(result.requires_review)
        self.assertTrue(result.block_automatic_registration)

        self.assertIn(
            "Simulated financial warning.",
            result.review_reasons
        )

    def test_combined_review_warnings(self):

        self.router.process.return_value = self.make_result(
            requires_review=True,
            reasons=["Simulated OCR review warning."]
        )

        text_hash = self.pipeline.text_hasher.calculate_hash(
            self.text
        )

        result = self.process(
            self.existing(text_hash=text_hash)
        )

        self.assertTrue(result.requires_review)

        self.assertIn(
            "Simulated OCR review warning.",
            result.review_reasons
        )

        self.assertTrue(
            any(
                reason.startswith("Duplicate:")
                for reason in result.review_reasons
            )
        )

    def test_unsupported_document(self):

        self.router.process.return_value = self.make_result(
            route=ProcessingRoute.UNSUPPORTED,
            requires_review=True,
            reasons=["Unsupported document."]
        )

        result = self.process()

        self.assertIsNotNone(result.fingerprint.text_hash)

        self.assertIsNone(
            result.fingerprint.financial_fingerprint
        )

        self.assertTrue(result.block_automatic_registration)

    def test_incomplete_financial_identity(self):

        incomplete_invoice = self.invoice.model_copy(
            update={"invoice_number": None}
        )

        self.router.process.return_value = self.make_result(
            invoice=incomplete_invoice,
            requires_review=True,
            reasons=["Missing field: invoice_number"]
        )

        result = self.process()

        self.assertIsNone(
            result.fingerprint.financial_fingerprint
        )

        self.assertTrue(result.requires_review)

    def test_reused_document_id_rejected(self):

        with self.assertRaisesRegex(
            DuplicateAwareProcessingError,
            "Document ID already exists"
        ):

            self.process(
                self.existing(document_id="DOC-NEW")
            )

        self.router.process.assert_not_called()

    def test_source_file_changed_during_processing(self):

        original_result = self.router.process.return_value

        def modify_file(*args, **kwargs):

            self.path.write_bytes(b"changed file contents")

            return original_result

        self.router.process.side_effect = modify_file

        with self.assertRaisesRegex(
            DuplicateAwareProcessingError,
            "Source file changed"
        ):

            self.process()

    def test_processing_failure_propagation(self):

        from .document_router import DocumentRoutingError

        self.router.process.side_effect = DocumentRoutingError(
            "Simulated processing failure."
        )

        with self.assertRaises(DocumentRoutingError):

            self.process()


# ==========================================
# 4. RUN AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DUPLICATE-AWARE PIPELINE TEST")
    print("=" * 65, flush=True)

    unittest.main(verbosity=2)
