# DOCUFLOW AI - INTELLIGENT DOCUMENT ROUTER

import re
import time

from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ..schemas.document_classification import (
    DocumentClassification,
    DocumentType
)

from .document_classifier import (
    DocumentClassifier,
    DocumentClassificationError
)

from .hybrid_pdf_extractor import (
    HybridPDFExtractor,
    HybridPDFExtractionResult,
    HybridPDFExtractionError
)

from .invoice_pipeline import (
    InvoicePipeline,
    InvoiceProcessingResult
)

from .invoice_extractor import InvoiceExtractionError

from .receipt_pipeline import (
    ReceiptPipeline,
    ReceiptProcessingResult,
    ReceiptPipelineError
)


# ==========================================
# 1. ROUTING OPTIONS
# ==========================================

class ProcessingRoute(str, Enum):
    INVOICE = "invoice"
    RECEIPT = "receipt"
    UNSUPPORTED = "unsupported"
    MANUAL_REVIEW = "manual_review"


class DocumentRoutingError(Exception):
    """Raised when document processing fails."""


# ==========================================
# 2. UNIFIED PROCESSING RESULT
# ==========================================

class DocumentRoutingResult(BaseModel):
    """Complete result of unified document processing."""

    document: HybridPDFExtractionResult

    classification: DocumentClassification

    classification_metadata: dict[str, Any]

    route: ProcessingRoute

    invoice_result: InvoiceProcessingResult | None = None

    receipt_result: ReceiptProcessingResult | None = None

    requires_review: bool

    review_reasons: list[str]

    total_processing_time_seconds: float


# ==========================================
# 3. CONSERVATIVE ROUTING INDICATORS
# ==========================================

# These patterns recognize selected English billing
# and payment indicators in the actual document.

FLAGS = re.IGNORECASE | re.MULTILINE

INVOICE_IDENTITY_PATTERN = re.compile(
    r"^[ \t]*(?:(?:tax|sales|commercial|service|paid)"
    r"[ \t]+)?invoice"
    r"(?:[ \t]*$|[ \t]+(?:number|no\.?|id|"
    r"[A-Z]+-[0-9]+)\b)"
    r"|^[ \t]*(?:service|utility|electricity|"
    r"monthly electricity|water|gas)[ \t]+bill[ \t]*$",
    FLAGS
)

BILLING_AMOUNT_PATTERN = re.compile(
    r"^[ \t]*(?:invoice total|total amount(?: due)?|"
    r"total due|total payable|amount due|"
    r"amount payable|sub[ \t-]?total)\b",
    FLAGS
)

PAYMENT_REQUEST_PATTERN = re.compile(
    r"^[ \t]*(?:payment due|due date|"
    r"please remit payment|payment requested|"
    r"payment terms)\b",
    FLAGS
)

RECEIPT_IDENTITY_PATTERN = re.compile(
    r"^[ \t]*(?:(?:payment|cash|purchase|rent|travel)"
    r"[ \t]+)?receipt[ \t]*$"
    r"|^[ \t]*receipt[ \t]+(?:number|no\.?|id|reference)\b"
    r"|^[ \t]*(?:payment acknowledgement|"
    r"fee payment confirmation)[ \t]*$",
    FLAGS
)

PAYMENT_CONFIRMATION_PATTERN = re.compile(
    r"^[ \t]*(?:payment successful|payment completed|"
    r"payment received successfully|"
    r"card payment approved|transaction approved|"
    r"amount received in full|"
    r"payment status[ \t]*:[ \t]*(?:successful|completed))\b",
    FLAGS
)

PAYMENT_AMOUNT_PATTERN = re.compile(
    r"^[ \t]*(?:total paid|amount paid|"
    r"amount received|payment received|"
    r"course fee received)\b[ \t]*:?"
    r"[ \t]*(?:[A-Z]{3}|₹|\$|€|£)?"
    r"[ \t]*[0-9]",
    FLAGS
)


def has_invoice_indicators(text: str) -> bool:
    """Require billing context, not just a numeric amount."""

    has_identity = bool(
        INVOICE_IDENTITY_PATTERN.search(text)
    )

    has_amount = bool(
        BILLING_AMOUNT_PATTERN.search(text)
    )

    has_payment_request = bool(
        PAYMENT_REQUEST_PATTERN.search(text)
    )

    return has_amount and (
        has_identity or has_payment_request
    )


def has_receipt_indicators(text: str) -> bool:
    """Require payment context and a reported payment amount."""

    has_identity = bool(
        RECEIPT_IDENTITY_PATTERN.search(text)
    )

    has_confirmation = bool(
        PAYMENT_CONFIRMATION_PATTERN.search(text)
    )

    has_amount = bool(
        PAYMENT_AMOUNT_PATTERN.search(text)
    )

    return has_amount and (
        has_identity or has_confirmation
    )


# ==========================================
# 4. DOCUMENT ROUTING SERVICE
# ==========================================

class DocumentRouter:

    def __init__(
        self,
        document_extractor: HybridPDFExtractor | None = None,
        classifier: DocumentClassifier | None = None,
        invoice_pipeline: InvoicePipeline | None = None,
        receipt_pipeline: ReceiptPipeline | None = None
    ):

        self.document_extractor = (
            document_extractor
            if document_extractor is not None
            else HybridPDFExtractor()
        )

        self.classifier = (
            classifier
            if classifier is not None
            else DocumentClassifier()
        )

        self.invoice_pipeline = (
            invoice_pipeline
            if invoice_pipeline is not None
            else InvoicePipeline()
        )

        self.receipt_pipeline = (
            receipt_pipeline
            if receipt_pipeline is not None
            else ReceiptPipeline()
        )

    def determine_route(
        self,
        classification: DocumentClassification,
        document_text: str
    ) -> tuple[ProcessingRoute, list[str]]:

        """Choose the processing route conservatively."""

        document_type = classification.document_type

        if document_type == DocumentType.UNKNOWN:

            return ProcessingRoute.MANUAL_REVIEW, [
                "Document category could not be reliably identified."
            ]

        if document_type == DocumentType.OTHER:

            return ProcessingRoute.UNSUPPORTED, [
                "This document category is not supported by the MVP."
            ]

        # Financial classifications require evidence.

        if not classification.evidence:

            return ProcessingRoute.MANUAL_REVIEW, [
                "Financial classification has no supporting evidence."
            ]

        if document_type == DocumentType.INVOICE:

            if has_invoice_indicators(document_text):

                return ProcessingRoute.INVOICE, []

            return ProcessingRoute.MANUAL_REVIEW, [
                "AI predicted invoice, but recognizable billing "
                "indicators were insufficient."
            ]

        if document_type == DocumentType.RECEIPT:

            if has_receipt_indicators(document_text):

                return ProcessingRoute.RECEIPT, []

            return ProcessingRoute.MANUAL_REVIEW, [
                "AI predicted receipt, but recognizable payment "
                "indicators were insufficient."
            ]

        return ProcessingRoute.MANUAL_REVIEW, [
            "No supported processing route was identified."
        ]

    def process(
        self,
        file_path: str | Path,
        language: str = "eng"
    ) -> DocumentRoutingResult:

        start_time = time.perf_counter()

        # STEP 1: Extract the document exactly once.

        try:

            document = self.document_extractor.extract(
                file_path,
                language=language
            )

        except HybridPDFExtractionError as exc:

            raise DocumentRoutingError(
                f"Document extraction failed: {exc}"
            ) from exc

        document_text = document.full_text

        if not document_text.strip():

            raise DocumentRoutingError(
                "Document contains no readable text."
            )

        # STEP 2: Classify the extracted text.

        try:

            classification, classification_metadata = (
                self.classifier.classify(document_text)
            )

        except DocumentClassificationError as exc:

            raise DocumentRoutingError(
                f"Document classification failed: {exc}"
            ) from exc

        # STEP 3: Select an appropriate route.

        route, routing_reasons = self.determine_route(
            classification,
            document_text
        )

        # STEP 4: Preserve document extraction warnings.

        review_reasons = [
            f"Document: {reason}"
            for reason in document.review_reasons
        ]

        if document.requires_review and not document.review_reasons:

            review_reasons.append(
                "Document extraction requested manual review."
            )

        review_reasons.extend(
            f"Routing: {reason}"
            for reason in routing_reasons
        )

        # STEP 5: Execute only the selected pipeline.

        invoice_result = None
        receipt_result = None

        if route == ProcessingRoute.INVOICE:

            try:

                invoice_result = (
                    self.invoice_pipeline.process(document_text)
                )

            except InvoiceExtractionError as exc:

                raise DocumentRoutingError(
                    f"Invoice processing failed: {exc}"
                ) from exc

            review_reasons.extend(
                f"Invoice: {reason}"
                for reason in invoice_result.review_reasons
            )

            if (
                invoice_result.requires_review
                and not invoice_result.review_reasons
            ):

                review_reasons.append(
                    "Invoice pipeline requested manual review."
                )

        elif route == ProcessingRoute.RECEIPT:

            try:

                receipt_result = (
                    self.receipt_pipeline.process(document_text)
                )

            except ReceiptPipelineError as exc:

                raise DocumentRoutingError(
                    f"Receipt processing failed: {exc}"
                ) from exc

            review_reasons.extend(
                f"Receipt: {reason}"
                for reason in receipt_result.review_reasons
            )

            if (
                receipt_result.requires_review
                and not receipt_result.review_reasons
            ):

                review_reasons.append(
                    "Receipt pipeline requested manual review."
                )

        # Other and unknown documents never enter
        # the financial processing pipelines.

        review_reasons = list(
            dict.fromkeys(review_reasons)
        )

        requires_review = bool(
            review_reasons
            or document.requires_review
            or route in {
                ProcessingRoute.UNSUPPORTED,
                ProcessingRoute.MANUAL_REVIEW
            }
            or (
                invoice_result is not None
                and invoice_result.requires_review
            )
            or (
                receipt_result is not None
                and receipt_result.requires_review
            )
        )

        # STEP 6: Return a unified processing result.

        return DocumentRoutingResult(
            document=document,
            classification=classification,
            classification_metadata=classification_metadata,
            route=route,
            invoice_result=invoice_result,
            receipt_result=receipt_result,
            requires_review=requires_review,
            review_reasons=review_reasons,
            total_processing_time_seconds=round(
                time.perf_counter() - start_time,
                3
            )
        )


# ==========================================
# 5. STANDALONE ROUTING TESTS
# ==========================================

if __name__ == "__main__":

    from unittest.mock import Mock

    from ..schemas.invoice import InvoiceData
    from ..schemas.receipt import ReceiptData

    from .financial_validator import FinancialValidator

    from .receipt_pipeline import ReceiptFinancialValidator

    from .hybrid_pdf_extractor import (
        HybridPDFPageResult,
        ExtractionMethod
    )

    print("=" * 65)
    print("DOCUFLOW AI - DOCUMENT ROUTER TEST")
    print("=" * 65)

    # --------------------------------------
    # CREATE CONTROLLED TEST RESULTS
    # --------------------------------------

    invoice_data = InvoiceData.model_validate({
        "invoice_number": "INV-TEST-001",
        "vendor_name": "EXAMPLE TECHNOLOGIES",
        "invoice_date": "2026-12-05",
        "currency": "INR",
        "subtotal": "1000.00",
        "tax": "180.00",
        "total": "1180.00"
    })

    invoice_output = InvoiceProcessingResult(
        invoice=invoice_data,
        financial_validation=FinancialValidator().validate(
            invoice_data
        ),
        requires_review=False,
        review_reasons=[],
        metadata={},
        total_processing_time_seconds=0.0
    )

    receipt_data = ReceiptData.model_validate({
        "receipt_number": "REC-TEST-001",
        "merchant_name": "EXAMPLE STORE",
        "receipt_date": "2026-12-05",
        "currency": "INR",
        "subtotal": "500.00",
        "tax": "25.00",
        "total_paid": "525.00",
        "payment_method": "UPI"
    })

    receipt_output = ReceiptProcessingResult(
        receipt=receipt_data,
        financial_validation=(
            ReceiptFinancialValidator().validate(receipt_data)
        ),
        requires_review=False,
        review_reasons=[],
        metadata={},
        total_processing_time_seconds=0.0
    )

    invoice_text = (
        "EXAMPLE TECHNOLOGIES\n"
        "INVOICE\n"
        "Invoice Number: INV-TEST-001\n"
        "Subtotal: 1000.00\n"
        "GST: 180.00\n"
        "Total Amount: 1180.00"
    )

    receipt_text = (
        "EXAMPLE STORE\n"
        "PAYMENT RECEIPT\n"
        "Receipt Number: REC-TEST-001\n"
        "Subtotal: 500.00\n"
        "Tax: 25.00\n"
        "Total Paid: 525.00\n"
        "Payment Method: UPI"
    )

    partial_text = (
        "Date: 28 November 2026\n"
        "Reference: P-829\n"
        "Description: Professional services\n"
        "Amount: 12000.00\n"
        "Remaining document unavailable."
    )

    # --------------------------------------
    # SYNTHETIC DOCUMENT FACTORY
    # --------------------------------------

    def make_document(
        text: str,
        ocr: bool = False
    ) -> HybridPDFExtractionResult:

        method = (
            ExtractionMethod.OCR
            if ocr
            else ExtractionMethod.DIGITAL_TEXT
        )

        reasons = (
            ["OCR-derived text requires manual verification."]
            if ocr
            else []
        )

        page = HybridPDFPageResult(
            page_number=1,
            extraction_method=method,
            text=text,
            character_count=len(text),
            ocr_result=None,
            requires_review=ocr,
            review_reasons=reasons
        )

        return HybridPDFExtractionResult(
            filename="synthetic.pdf",
            file_size_bytes=1000,
            page_count=1,
            extraction_method=method,
            pages=[page],
            full_text=f"[PAGE 1]\n{text}",
            total_characters=len(text),
            digital_page_count=0 if ocr else 1,
            ocr_page_count=1 if ocr else 0,
            digital_page_numbers=[] if ocr else [1],
            ocr_page_numbers=[1] if ocr else [],
            ocr_language="eng" if ocr else None,
            mean_ocr_page_confidence=95.0 if ocr else None,
            total_ocr_time_seconds=0.3 if ocr else 0.0,
            requires_review=ocr,
            review_reasons=reasons,
            processing_time_seconds=0.0
        )

    def make_router(
        text: str,
        document_type: DocumentType,
        ocr: bool = False
    ) -> DocumentRouter:

        document = make_document(text, ocr)

        classification = DocumentClassification(
            document_type=document_type,
            reason="Synthetic classification for routing test.",
            evidence=(
                []
                if document_type == DocumentType.UNKNOWN
                else [text.splitlines()[0]]
            )
        )

        document_extractor = Mock(
            spec=HybridPDFExtractor
        )

        document_extractor.extract.return_value = document

        classifier = Mock(
            spec=DocumentClassifier
        )

        classifier.classify.return_value = (
            classification,
            {"model": "mock"}
        )

        invoice_pipeline = Mock(
            spec=InvoicePipeline
        )

        invoice_pipeline.process.return_value = invoice_output

        receipt_pipeline = Mock(
            spec=ReceiptPipeline
        )

        receipt_pipeline.process.return_value = receipt_output

        return DocumentRouter(
            document_extractor=document_extractor,
            classifier=classifier,
            invoice_pipeline=invoice_pipeline,
            receipt_pipeline=receipt_pipeline
        )

    # --------------------------------------
    # TESTS 1-7: ROUTING DECISIONS
    # --------------------------------------

    cases = [
        (
            "INVOICE ROUTING",
            invoice_text,
            DocumentType.INVOICE,
            ProcessingRoute.INVOICE,
            False
        ),
        (
            "RECEIPT ROUTING",
            receipt_text,
            DocumentType.RECEIPT,
            ProcessingRoute.RECEIPT,
            False
        ),
        (
            "UNSUPPORTED DOCUMENT",
            "EMPLOYMENT AGREEMENT\nEmployee: Example",
            DocumentType.OTHER,
            ProcessingRoute.UNSUPPORTED,
            True
        ),
        (
            "UNKNOWN DOCUMENT",
            "Reference: X92\nAmount: 500.00",
            DocumentType.UNKNOWN,
            ProcessingRoute.MANUAL_REVIEW,
            True
        ),
        (
            "AMBIGUOUS INVOICE PREDICTION",
            partial_text,
            DocumentType.INVOICE,
            ProcessingRoute.MANUAL_REVIEW,
            True
        ),
        (
            "UNSUPPORTED RECEIPT PREDICTION",
            "Reference: Z18\nAmount: 850.00",
            DocumentType.RECEIPT,
            ProcessingRoute.MANUAL_REVIEW,
            True
        ),
        (
            "PAYMENT CONFIRMATION WITHOUT RECEIPT TITLE",
            "EXAMPLE SHOP\n"
            "Total Paid: 525.00\n"
            "Payment Successful",
            DocumentType.RECEIPT,
            ProcessingRoute.RECEIPT,
            False
        )
    ]

    passed = 0

    for number, case in enumerate(cases, start=1):

        name, text, doc_type, expected_route, review = case

        print(f"\n===== TEST {number}: {name} =====")

        router = make_router(text, doc_type)

        result = router.process("synthetic.pdf")

        assert result.route == expected_route
        assert result.classification.document_type == doc_type
        assert result.requires_review is review

        # Verify that extraction happened exactly once.

        router.document_extractor.extract.assert_called_once_with(
            "synthetic.pdf",
            language="eng"
        )

        router.classifier.classify.assert_called_once_with(
            result.document.full_text
        )

        # Verify that only the correct pipeline ran.

        if expected_route == ProcessingRoute.INVOICE:

            router.invoice_pipeline.process.assert_called_once_with(
                result.document.full_text
            )

            router.receipt_pipeline.process.assert_not_called()

            assert result.invoice_result is not None
            assert result.receipt_result is None

        elif expected_route == ProcessingRoute.RECEIPT:

            router.receipt_pipeline.process.assert_called_once_with(
                result.document.full_text
            )

            router.invoice_pipeline.process.assert_not_called()

            assert result.receipt_result is not None
            assert result.invoice_result is None

        else:

            router.invoice_pipeline.process.assert_not_called()
            router.receipt_pipeline.process.assert_not_called()

            assert result.invoice_result is None
            assert result.receipt_result is None

        print("AI Category:", doc_type.value)
        print("Processing Route:", result.route.value)
        print("Requires Review:", result.requires_review)
        print("Review Reasons:", result.review_reasons)

        passed += 1
        print(f"TEST {number}: PASSED")

    # --------------------------------------
    # TEST 8: OCR REVIEW PROPAGATION
    # --------------------------------------

    print("\n===== TEST 8: OCR REVIEW PROPAGATION =====")

    router = make_router(
        invoice_text,
        DocumentType.INVOICE,
        ocr=True
    )

    result = router.process(
        "synthetic.pdf",
        language="eng+hin+mar"
    )

    assert result.route == ProcessingRoute.INVOICE
    assert result.requires_review is True

    assert any(
        "OCR-derived text" in reason
        for reason in result.review_reasons
    )

    router.document_extractor.extract.assert_called_once_with(
        "synthetic.pdf",
        language="eng+hin+mar"
    )

    passed += 1
    print("TEST 8: PASSED")

    # --------------------------------------
    # TEST 9: INVOICE REVIEW PROPAGATION
    # --------------------------------------

    print("\n===== TEST 9: INVOICE REVIEW PROPAGATION =====")

    router = make_router(
        invoice_text,
        DocumentType.INVOICE
    )

    router.invoice_pipeline.process.return_value = (
        invoice_output.model_copy(
            update={
                "requires_review": True,
                "review_reasons": [
                    "Simulated invoice warning."
                ]
            }
        )
    )

    result = router.process("synthetic.pdf")

    assert result.requires_review is True

    assert (
        "Invoice: Simulated invoice warning."
        in result.review_reasons
    )

    passed += 1
    print("TEST 9: PASSED")

    # --------------------------------------
    # TEST 10: RECEIPT REVIEW PROPAGATION
    # --------------------------------------

    print("\n===== TEST 10: RECEIPT REVIEW PROPAGATION =====")

    router = make_router(
        receipt_text,
        DocumentType.RECEIPT
    )

    router.receipt_pipeline.process.return_value = (
        receipt_output.model_copy(
            update={
                "requires_review": True,
                "review_reasons": [
                    "Simulated receipt warning."
                ]
            }
        )
    )

    result = router.process("synthetic.pdf")

    assert result.requires_review is True

    assert (
        "Receipt: Simulated receipt warning."
        in result.review_reasons
    )

    passed += 1
    print("TEST 10: PASSED")

    # --------------------------------------
    # TESTS 11-14: FAILURE HANDLING
    # --------------------------------------

    failure_cases = [
        (
            "PDF EXTRACTION FAILURE",
            "document_extractor",
            "extract",
            HybridPDFExtractionError("Simulated PDF failure"),
            "Document extraction failed",
            DocumentType.INVOICE,
            invoice_text
        ),
        (
            "CLASSIFICATION FAILURE",
            "classifier",
            "classify",
            DocumentClassificationError("Simulated AI failure"),
            "Document classification failed",
            DocumentType.INVOICE,
            invoice_text
        ),
        (
            "INVOICE PIPELINE FAILURE",
            "invoice_pipeline",
            "process",
            InvoiceExtractionError("Simulated invoice failure"),
            "Invoice processing failed",
            DocumentType.INVOICE,
            invoice_text
        ),
        (
            "RECEIPT PIPELINE FAILURE",
            "receipt_pipeline",
            "process",
            ReceiptPipelineError("Simulated receipt failure"),
            "Receipt processing failed",
            DocumentType.RECEIPT,
            receipt_text
        )
    ]

    for number, case in enumerate(
        failure_cases,
        start=11
    ):

        (
            name,
            component,
            method,
            error,
            expected_message,
            doc_type,
            text
        ) = case

        print(f"\n===== TEST {number}: {name} =====")

        router = make_router(text, doc_type)

        mocked_component = getattr(router, component)
        mocked_method = getattr(mocked_component, method)

        mocked_method.side_effect = error

        try:

            router.process("synthetic.pdf")

        except DocumentRoutingError as exc:

            assert expected_message in str(exc)
            assert exc.__cause__ is error

            print(f"Correctly handled: {exc}")

        else:

            raise AssertionError(
                "Processing failure was not handled."
            )

        if component in {
            "document_extractor",
            "classifier"
        }:

            router.invoice_pipeline.process.assert_not_called()
            router.receipt_pipeline.process.assert_not_called()

        elif component == "invoice_pipeline":

            router.receipt_pipeline.process.assert_not_called()

        elif component == "receipt_pipeline":

            router.invoice_pipeline.process.assert_not_called()

        passed += 1
        print(f"TEST {number}: PASSED")

    # --------------------------------------
    # FINAL SUMMARY
    # --------------------------------------

    print("\n" + "=" * 65)
    print("DOCUMENT ROUTER TEST SUMMARY")
    print("=" * 65)

    print(f"Tests Passed: {passed}/14")
    print("Invoice Routing: PASSED")
    print("Receipt Routing: PASSED")
    print("Unsupported Document Protection: PASSED")
    print("Unknown Document Protection: PASSED")
    print("Conservative Routing Checks: PASSED")
    print("Single Document Extraction: PASSED")
    print("OCR Review Propagation: PASSED")
    print("Invoice Review Propagation: PASSED")
    print("Receipt Review Propagation: PASSED")
    print("Processing Failure Handling: PASSED")

    assert passed == 14

    print("\nALL 14 DOCUMENT ROUTER TESTS PASSED")
    print("=" * 65)
