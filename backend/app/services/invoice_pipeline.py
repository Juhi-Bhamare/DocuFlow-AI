# ==========================================
# DOCUFLOW AI - INVOICE PROCESSING PIPELINE
# ==========================================

import json
import time

from typing import Any

from pydantic import BaseModel

from ..schemas.invoice import InvoiceData

from .invoice_extractor import (
    InvoiceExtractor,
    InvoiceExtractionError
)

from .financial_validator import (
    FinancialValidator,
    FinancialValidationResult,
    VerificationStatus
)


# ==========================================
# 1. PIPELINE RESULT MODEL
# ==========================================

class InvoiceProcessingResult(BaseModel):
    """
    Contains the complete result of
    processing an invoice.
    """

    invoice: InvoiceData

    financial_validation: FinancialValidationResult

    requires_review: bool

    review_reasons: list[str]

    metadata: dict[str, Any]

    total_processing_time_seconds: float


# ==========================================
# 2. INVOICE PROCESSING PIPELINE
# ==========================================

class InvoicePipeline:

    def __init__(
        self,
        extractor: InvoiceExtractor | None = None,
        validator: FinancialValidator | None = None
    ):

        # Initialize or reuse existing services.

        self.extractor = (
            extractor if extractor is not None
            else InvoiceExtractor()
        )

        self.validator = (
            validator if validator is not None
            else FinancialValidator()
        )


    # ======================================
    # 3. PROCESS AN INVOICE
    # ======================================

    def process(
        self,
        invoice_text: str
    ) -> InvoiceProcessingResult:

        start_time = time.perf_counter()


        # ----------------------------------
        # STAGE 1: AI INFORMATION EXTRACTION
        # AND PYDANTIC VALIDATION
        # ----------------------------------

        invoice, metadata = self.extractor.extract(
            invoice_text
        )


        # ----------------------------------
        # STAGE 2: FINANCIAL VERIFICATION
        # ----------------------------------

        financial_result = self.validator.validate(
            invoice
        )


        # ----------------------------------
        # STAGE 3: IDENTIFY REVIEW REASONS
        # ----------------------------------

        review_reasons = []

        # Convert the invoice model into
        # a Python dictionary.

        invoice_fields = invoice.model_dump()

        # Identify missing invoice information.

        for field_name, value in invoice_fields.items():

            if value is None:

                review_reasons.append(
                    f"Missing field: {field_name}"
                )


        # Include financial verification problems.

        if financial_result.requires_review:

            review_reasons.append(
                financial_result.message
            )


        # Review is required whenever
        # at least one problem is detected.

        requires_review = bool(review_reasons)


        # ----------------------------------
        # STAGE 4: CALCULATE PROCESSING TIME
        # ----------------------------------

        elapsed_time = (
            time.perf_counter() - start_time
        )


        # ----------------------------------
        # STAGE 5: RETURN COMPLETE RESULT
        # ----------------------------------

        return InvoiceProcessingResult(

            invoice=invoice,

            financial_validation=financial_result,

            requires_review=requires_review,

            review_reasons=review_reasons,

            metadata=metadata,

            total_processing_time_seconds=round(
                elapsed_time, 3
            )

        )


# ==========================================
# 4. STANDALONE PIPELINE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 55)
    print("DOCUFLOW AI - INVOICE PIPELINE TEST")
    print("=" * 55)

    pipeline = InvoicePipeline()

    try:

        # ----------------------------------
        # TEST 1: COMPLETE BALANCED INVOICE
        # ----------------------------------

        print("\n===== TEST 1: BALANCED INVOICE =====")

        balanced_invoice = """
INVOICE
Invoice Number: INV-2026-101
Vendor: ABC Technologies
Invoice Date: 05 December 2026
Currency: INR

Subtotal: 10000
GST: 1800
Total Amount: 11800
"""

        result = pipeline.process(
            balanced_invoice
        )

        print(
            result.model_dump_json(indent=4)
        )

        assert (
            result.financial_validation.status
            == VerificationStatus.BALANCED
        )

        assert result.requires_review is False

        assert result.review_reasons == []

        print("\nTEST 1: PASSED")


        # ----------------------------------
        # TEST 2: FINANCIAL MISMATCH
        # ----------------------------------

        print("\n===== TEST 2: FINANCIAL MISMATCH =====")

        mismatched_invoice = """
INVOICE
Invoice Number: INV-2026-102
Vendor: ABC Technologies
Invoice Date: 05 December 2026
Currency: INR

Subtotal: 10000
GST: 1800
Total Amount: 12000
"""

        result = pipeline.process(
            mismatched_invoice
        )

        print(
            result.model_dump_json(indent=4)
        )

        assert (
            result.financial_validation.status
            == VerificationStatus.MISMATCH
        )

        assert (
            result.financial_validation.difference
            == 200
        )

        assert result.requires_review is True

        print("\nTEST 2: PASSED")


        # ----------------------------------
        # TEST 3: INCOMPLETE INVOICE
        # ----------------------------------

        print("\n===== TEST 3: INCOMPLETE INVOICE =====")

        incomplete_invoice = """
INVOICE
Invoice Number: INV-2026-103
Vendor: XYZ Solutions
Currency: INR

Total Amount: 5000
"""

        result = pipeline.process(
            incomplete_invoice
        )

        print(
            result.model_dump_json(indent=4)
        )

        assert (
            result.financial_validation.status
            == VerificationStatus.INCOMPLETE
        )

        assert result.requires_review is True

        assert (
            "Missing field: invoice_date"
            in result.review_reasons
        )

        assert (
            "Missing field: tax"
            in result.review_reasons
        )

        assert (
            "Missing field: subtotal"
            in result.review_reasons
        )

        print("\nTEST 3: PASSED")


        # ----------------------------------
        # TEST 4: BALANCED BUT MISSING DATE
        # ----------------------------------

        print("\n===== TEST 4: MISSING INVOICE DATE =====")

        missing_date_invoice = """
INVOICE
Invoice Number: INV-2026-104
Vendor: ABC Technologies
Currency: INR

Subtotal: 10000
GST: 1800
Total Amount: 11800
"""

        result = pipeline.process(
            missing_date_invoice
        )

        print(
            result.model_dump_json(indent=4)
        )

        assert (
            result.financial_validation.status
            == VerificationStatus.BALANCED
        )

        assert result.requires_review is True

        assert (
            "Missing field: invoice_date"
            in result.review_reasons
        )

        print("\nTEST 4: PASSED")


        # ----------------------------------
        # TEST 5: EMPTY DOCUMENT
        # ----------------------------------

        print("\n===== TEST 5: EMPTY DOCUMENT =====")

        try:

            pipeline.process("   ")

        except InvoiceExtractionError:

            print(
                "Empty document correctly rejected."
            )

            print("TEST 5: PASSED")

        else:

            raise AssertionError(
                "Empty document was incorrectly accepted."
            )


        # ----------------------------------
        # FINAL TEST SUMMARY
        # ----------------------------------

        print("\n" + "=" * 55)

        print(
            "ALL 5 INVOICE PIPELINE TESTS PASSED"
        )

        print("=" * 55)


    except (InvoiceExtractionError, AssertionError) as exc:

        print("\nINVOICE PIPELINE TEST: FAILED")

        print(f"Error: {exc}")

        raise SystemExit(1)
