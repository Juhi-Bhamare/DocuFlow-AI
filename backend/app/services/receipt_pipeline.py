# ==========================================
# DOCUFLOW AI - RECEIPT PROCESSING PIPELINE
# ==========================================

import time

from decimal import Decimal
from typing import Any
from unittest.mock import patch

from pydantic import BaseModel

from ..schemas.receipt import ReceiptData

from .receipt_extractor import (
    ReceiptExtractor,
    ReceiptExtractionError
)

from .financial_validator import (
    VerificationStatus,
    FinancialValidationResult
)


# ==========================================
# 1. CUSTOM EXCEPTION
# ==========================================

class ReceiptPipelineError(Exception):
    """Raised when receipt processing fails."""


# ==========================================
# 2. PROCESSING RESULT SCHEMA
# ==========================================

class ReceiptProcessingResult(BaseModel):
    """Complete result of processing a receipt."""

    receipt: ReceiptData

    financial_validation: FinancialValidationResult

    requires_review: bool

    review_reasons: list[str]

    metadata: dict[str, Any]

    total_processing_time_seconds: float


# ==========================================
# 3. RECEIPT FINANCIAL VALIDATOR
# ==========================================

class ReceiptFinancialValidator:
    """
    Validate receipt arithmetic without using AI.

    Expected total = subtotal + tax
    Difference = total paid - expected total
    """

    def validate(
        self,
        receipt: ReceiptData
    ) -> FinancialValidationResult:

        financial_fields = {
            "subtotal": receipt.subtotal,
            "tax": receipt.tax,
            "total_paid": receipt.total_paid
        }

        missing_fields = [
            name
            for name, value in financial_fields.items()
            if value is None
        ]

        # Calculate an expected total only when
        # both subtotal and tax are explicitly available.

        expected_total = None

        if (
            receipt.subtotal is not None
            and receipt.tax is not None
        ):
            expected_total = (
                receipt.subtotal + receipt.tax
            )

        # Missing financial values prevent
        # complete arithmetic verification.

        if missing_fields:

            return FinancialValidationResult(
                status=VerificationStatus.INCOMPLETE,
                expected_total=expected_total,
                reported_total=receipt.total_paid,
                difference=None,
                missing_fields=missing_fields,
                requires_review=True,
                message=(
                    "Receipt arithmetic could not be "
                    "fully verified because financial "
                    "information is missing."
                )
            )

        # At this point all three values are available.

        assert expected_total is not None
        assert receipt.total_paid is not None

        difference = (
            receipt.total_paid - expected_total
        )

        # Compare using Decimal instead of float.

        if difference == Decimal("0"):

            return FinancialValidationResult(
                status=VerificationStatus.BALANCED,
                expected_total=expected_total,
                reported_total=receipt.total_paid,
                difference=difference,
                missing_fields=[],
                requires_review=False,
                message=(
                    "Subtotal and tax match "
                    "the reported total paid."
                )
            )

        # The reported total does not match
        # the expected arithmetic result.

        return FinancialValidationResult(
            status=VerificationStatus.MISMATCH,
            expected_total=expected_total,
            reported_total=receipt.total_paid,
            difference=difference,
            missing_fields=[],
            requires_review=True,
            message=(
                "Reported total paid differs "
                "from subtotal plus tax."
            )
        )


# ==========================================
# 4. RECEIPT PROCESSING PIPELINE
# ==========================================

class ReceiptPipeline:

    def __init__(
        self,
        extractor: ReceiptExtractor | None = None,
        validator: ReceiptFinancialValidator | None = None
    ):

        self.extractor = (
            extractor
            if extractor is not None
            else ReceiptExtractor()
        )

        self.validator = (
            validator
            if validator is not None
            else ReceiptFinancialValidator()
        )

    def process(
        self,
        receipt_text: str
    ) -> ReceiptProcessingResult:

        start_time = time.perf_counter()

        # STEP 1: Extract structured receipt information.

        try:

            receipt, metadata = self.extractor.extract(
                receipt_text
            )

        except ReceiptExtractionError as exc:

            raise ReceiptPipelineError(
                f"Receipt processing failed: {exc}"
            ) from exc

        # STEP 2: Validate financial arithmetic.

        financial_result = self.validator.validate(
            receipt
        )

        # STEP 3: Preserve extraction review warnings.

        review_reasons = list(
            metadata.get("review_reasons", [])
        )

        # Preserve an extraction review flag even
        # if no detailed reason was supplied.

        if (
            metadata.get("requires_review", False)
            and not review_reasons
        ):

            review_reasons.append(
                "Receipt extractor requested manual review."
            )

        # STEP 4: Identify missing receipt fields.

        for field_name, value in (
            receipt.model_dump().items()
        ):

            if value is None:

                review_reasons.append(
                    f"Missing field: {field_name}"
                )

        # STEP 5: Include financial validation warnings.

        if financial_result.requires_review:

            review_reasons.append(
                financial_result.message
            )

        # Remove duplicate review reasons.

        review_reasons = list(
            dict.fromkeys(review_reasons)
        )

        requires_review = bool(
            review_reasons
            or financial_result.requires_review
            or metadata.get("requires_review", False)
        )

        # STEP 6: Return consolidated result.

        return ReceiptProcessingResult(
            receipt=receipt,
            financial_validation=financial_result,
            requires_review=requires_review,
            review_reasons=review_reasons,
            metadata=metadata,
            total_processing_time_seconds=round(
                time.perf_counter() - start_time,
                3
            )
        )


# ==========================================
# 5. DISPLAY TEST RESULTS
# ==========================================

def display_result(
    result: ReceiptProcessingResult
):

    print("\nReceipt Data:")
    print(result.receipt.model_dump_json(indent=4))

    print("\nFinancial Validation:")
    print(
        result.financial_validation.model_dump_json(
            indent=4
        )
    )

    print("\nRequires Review:", result.requires_review)
    print("Review Reasons:", result.review_reasons)

    print(
        "Processing Time:",
        result.total_processing_time_seconds,
        "seconds"
    )


# ==========================================
# 6. STANDALONE TESTS
# ==========================================

if __name__ == "__main__":

    from .receipt_extractor import TEST_CASES

    print("=" * 65)
    print("DOCUFLOW AI - RECEIPT PROCESSING PIPELINE TEST")
    print("=" * 65)

    pipeline = ReceiptPipeline()

    passed_tests = 0

    base_data = {
        "receipt_number": "REC-TEST-001",
        "merchant_name": "EXAMPLE STORE",
        "receipt_date": "2026-12-05",
        "currency": "INR",
        "subtotal": "800.00",
        "tax": "40.00",
        "total_paid": "840.00",
        "payment_method": "Card"
    }

    # --------------------------------------
    # TEST 1: LIVE COMPLETE RECEIPT
    # --------------------------------------

    print("\n===== TEST 1: LIVE COMPLETE RECEIPT =====")

    result = pipeline.process(
        TEST_CASES[0]["text"]
    )

    display_result(result)

    assert result.receipt == ReceiptData.model_validate(
        TEST_CASES[0]["expected"]
    )

    assert (
        result.financial_validation.status
        == VerificationStatus.BALANCED
    )

    assert result.requires_review is False
    assert result.review_reasons == []

    passed_tests += 1
    print("TEST 1: PASSED")

    # --------------------------------------
    # TEST 2: LIVE CASH RECEIPT WITH CHANGE
    # --------------------------------------

    print("\n===== TEST 2: LIVE CASH RECEIPT =====")

    result = pipeline.process(
        TEST_CASES[2]["text"]
    )

    display_result(result)

    assert result.receipt == ReceiptData.model_validate(
        TEST_CASES[2]["expected"]
    )

    assert result.receipt.subtotal is None
    assert result.receipt.total_paid == Decimal("120")

    assert (
        result.financial_validation.status
        == VerificationStatus.INCOMPLETE
    )

    assert result.requires_review is True

    assert "Missing field: subtotal" in (
        result.review_reasons
    )

    # If the extractor suppressed an unsupported
    # subtotal, the warning must remain visible.

    for reason in result.metadata.get(
        "review_reasons", []
    ):

        assert reason in result.review_reasons

    passed_tests += 1
    print("TEST 2: PASSED")

    # --------------------------------------
    # TESTS 3-9: DETERMINISTIC SCENARIOS
    # --------------------------------------

    # Mock the extractor so these tests verify
    # pipeline behavior independently of Qwen3.

    validation_cases = [
        {
            "name": "FINANCIAL MISMATCH",
            "updates": {
                "total_paid": "900.00"
            },
            "metadata": {},
            "status": VerificationStatus.MISMATCH,
            "expected_total": Decimal("840.00"),
            "difference": Decimal("60.00"),
            "missing_fields": [],
            "requires_review": True,
            "required_reasons": []
        },
        {
            "name": "MISSING TAX",
            "updates": {
                "tax": None
            },
            "metadata": {},
            "status": VerificationStatus.INCOMPLETE,
            "expected_total": None,
            "difference": None,
            "missing_fields": ["tax"],
            "requires_review": True,
            "required_reasons": [
                "Missing field: tax"
            ]
        },
        {
            "name": "EXPLICIT ZERO TAX",
            "updates": {
                "subtotal": "500.00",
                "tax": "0.00",
                "total_paid": "500.00"
            },
            "metadata": {},
            "status": VerificationStatus.BALANCED,
            "expected_total": Decimal("500.00"),
            "difference": Decimal("0.00"),
            "missing_fields": [],
            "requires_review": False,
            "required_reasons": []
        },
        {
            "name": "DECIMAL PRECISION",
            "updates": {
                "subtotal": "0.10",
                "tax": "0.20",
                "total_paid": "0.30"
            },
            "metadata": {},
            "status": VerificationStatus.BALANCED,
            "expected_total": Decimal("0.30"),
            "difference": Decimal("0.00"),
            "missing_fields": [],
            "requires_review": False,
            "required_reasons": []
        },
        {
            "name": "BALANCED BUT MISSING PAYMENT METHOD",
            "updates": {
                "payment_method": None
            },
            "metadata": {},
            "status": VerificationStatus.BALANCED,
            "expected_total": Decimal("840.00"),
            "difference": Decimal("0.00"),
            "missing_fields": [],
            "requires_review": True,
            "required_reasons": [
                "Missing field: payment_method"
            ]
        },
        {
            "name": "MISSING TOTAL PAID",
            "updates": {
                "total_paid": None
            },
            "metadata": {},
            "status": VerificationStatus.INCOMPLETE,
            "expected_total": Decimal("840.00"),
            "difference": None,
            "missing_fields": ["total_paid"],
            "requires_review": True,
            "required_reasons": [
                "Missing field: total_paid"
            ]
        },
        {
            "name": "EXTRACTION WARNING PROPAGATION",
            "updates": {},
            "metadata": {
                "requires_review": True,
                "review_reasons": [
                    "Simulated source verification warning."
                ]
            },
            "status": VerificationStatus.BALANCED,
            "expected_total": Decimal("840.00"),
            "difference": Decimal("0.00"),
            "missing_fields": [],
            "requires_review": True,
            "required_reasons": [
                "Simulated source verification warning."
            ]
        }
    ]

    for number, case in enumerate(
        validation_cases,
        start=3
    ):

        print(
            f"\n===== TEST {number}: "
            f"{case['name']} ====="
        )

        receipt = ReceiptData.model_validate({
            **base_data,
            **case["updates"]
        })

        with patch.object(
            pipeline.extractor,
            "extract",
            return_value=(
                receipt,
                case["metadata"]
            )
        ):

            result = pipeline.process(
                "Synthetic test receipt"
            )

        display_result(result)

        financial = result.financial_validation

        assert financial.status == case["status"]

        assert (
            financial.expected_total
            == case["expected_total"]
        )

        assert (
            financial.reported_total
            == receipt.total_paid
        )

        assert (
            financial.difference
            == case["difference"]
        )

        assert (
            financial.missing_fields
            == case["missing_fields"]
        )

        assert financial.requires_review == (
            case["status"] != VerificationStatus.BALANCED
        )

        assert (
            result.requires_review
            is case["requires_review"]
        )

        # Ensure the pipeline does not modify
        # extracted receipt values.

        assert result.receipt == receipt

        for reason in case["required_reasons"]:

            assert reason in result.review_reasons

        if financial.requires_review:

            assert financial.message in (
                result.review_reasons
            )

        if not case["requires_review"]:

            assert result.review_reasons == []

        passed_tests += 1

        print(f"TEST {number}: PASSED")

    # --------------------------------------
    # TEST 10: REVIEW FLAG WITHOUT REASON
    # --------------------------------------

    print("\n===== TEST 10: REVIEW FLAG PRESERVATION =====")

    receipt = ReceiptData.model_validate(base_data)

    with patch.object(
        pipeline.extractor,
        "extract",
        return_value=(
            receipt,
            {
                "requires_review": True,
                "review_reasons": []
            }
        )
    ):

        result = pipeline.process(
            "Synthetic test receipt"
        )

    assert result.requires_review is True

    assert (
        "Receipt extractor requested manual review."
        in result.review_reasons
    )

    assert (
        result.financial_validation.status
        == VerificationStatus.BALANCED
    )

    passed_tests += 1
    print("TEST 10: PASSED")

    # --------------------------------------
    # TEST 11: EXTRACTION FAILURE HANDLING
    # --------------------------------------

    print("\n===== TEST 11: EXTRACTION FAILURE =====")

    with patch.object(
        pipeline.extractor,
        "extract",
        side_effect=ReceiptExtractionError(
            "Simulated extraction failure"
        )
    ):

        try:

            pipeline.process(
                "Synthetic test receipt"
            )

        except ReceiptPipelineError as exc:

            assert "Receipt processing failed" in str(exc)

            assert isinstance(
                exc.__cause__,
                ReceiptExtractionError
            )

            print(f"Correctly rejected: {exc}")

        else:

            raise AssertionError(
                "Extraction failure was not propagated."
            )

    passed_tests += 1
    print("TEST 11: PASSED")

    # --------------------------------------
    # FINAL SUMMARY
    # --------------------------------------

    print("\n" + "=" * 65)
    print("RECEIPT PROCESSING PIPELINE TEST SUMMARY")
    print("=" * 65)

    print(f"Tests Passed: {passed_tests}/11")

    print("Live AI Integration Tests: 2/2")
    print("Deterministic and Mocked Tests: 9/9")
    print("Balanced Receipt Validation: PASSED")
    print("Financial Mismatch Detection: PASSED")
    print("Incomplete Receipt Detection: PASSED")
    print("Decimal Arithmetic: PASSED")
    print("Missing Field Review: PASSED")
    print("Extraction Warning Propagation: PASSED")
    print("Extraction Failure Handling: PASSED")

    assert passed_tests == 11

    print("\nALL 11 RECEIPT PIPELINE TESTS PASSED")
    print("=" * 65)
