# ==========================================
# DOCUFLOW AI - FINANCIAL VALIDATION SERVICE
# ==========================================

from decimal import Decimal
from enum import Enum

from pydantic import BaseModel

from ..schemas.invoice import InvoiceData


# ==========================================
# 1. FINANCIAL VERIFICATION STATUS
# ==========================================

class VerificationStatus(str, Enum):

    BALANCED = "balanced"

    MISMATCH = "mismatch"

    INCOMPLETE = "incomplete"


# ==========================================
# 2. FINANCIAL VERIFICATION RESULT
# ==========================================

class FinancialValidationResult(BaseModel):
    """
    Represents the result of independent
    financial arithmetic verification.
    """

    status: VerificationStatus

    expected_total: Decimal | None

    reported_total: Decimal | None

    difference: Decimal | None

    missing_fields: list[str]

    requires_review: bool

    message: str


# ==========================================
# 3. FINANCIAL VALIDATION SERVICE
# ==========================================

class FinancialValidator:

    def validate(
        self,
        invoice: InvoiceData
    ) -> FinancialValidationResult:

        # Identify unavailable financial information.

        missing_fields = []

        financial_fields = {

            "subtotal": invoice.subtotal,

            "tax": invoice.tax,

            "total": invoice.total

        }

        for field_name, value in financial_fields.items():

            if value is None:

                missing_fields.append(field_name)


        # Calculate the expected total only when
        # both subtotal and tax are available.

        expected_total = None

        if (
            invoice.subtotal is not None
            and invoice.tax is not None
        ):

            expected_total = (
                invoice.subtotal + invoice.tax
            )


        # --------------------------------------
        # CASE 1: INCOMPLETE INFORMATION
        # --------------------------------------

        if missing_fields:

            return FinancialValidationResult(

                status=VerificationStatus.INCOMPLETE,

                expected_total=expected_total,

                reported_total=invoice.total,

                difference=None,

                missing_fields=missing_fields,

                requires_review=True,

                message=(
                    "Financial verification cannot be "
                    "completed. Required amounts are missing."
                )

            )


        # All three financial amounts are now available.

        difference = invoice.total - expected_total


        # --------------------------------------
        # CASE 2: BALANCED INVOICE
        # --------------------------------------

        if difference == Decimal("0"):

            return FinancialValidationResult(

                status=VerificationStatus.BALANCED,

                expected_total=expected_total,

                reported_total=invoice.total,

                difference=difference,

                missing_fields=[],

                requires_review=False,

                message=(
                    "The reported total matches "
                    "the subtotal plus tax."
                )

            )


        # --------------------------------------
        # CASE 3: FINANCIAL MISMATCH
        # --------------------------------------

        return FinancialValidationResult(

            status=VerificationStatus.MISMATCH,

            expected_total=expected_total,

            reported_total=invoice.total,

            difference=difference,

            missing_fields=[],

            requires_review=True,

            message=(
                "The reported total does not match "
                "the subtotal plus tax. "
                "Manual review is required."
            )

        )


# ==========================================
# 4. STANDALONE FINANCIAL VALIDATION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 55)
    print("DOCUFLOW AI - FINANCIAL VALIDATION TEST")
    print("=" * 55)

    validator = FinancialValidator()

    base_invoice = {

        "invoice_number": "INV-001",

        "vendor_name": "ABC Technologies",

        "invoice_date": "2026-12-05",

        "currency": "INR",

        "subtotal": "10000",

        "tax": "1800",

        "total": "11800"

    }


    # --------------------------------------
    # TEST 1: BALANCED INVOICE
    # --------------------------------------

    print("\n===== TEST 1: BALANCED INVOICE =====")

    invoice = InvoiceData.model_validate(
        base_invoice
    )

    result = validator.validate(invoice)

    assert result.status == VerificationStatus.BALANCED

    assert result.difference == Decimal("0")

    assert result.requires_review is False

    print(result.model_dump_json(indent=4))

    print("TEST 1: PASSED")


    # --------------------------------------
    # TEST 2: FINANCIAL MISMATCH
    # --------------------------------------

    print("\n===== TEST 2: FINANCIAL MISMATCH =====")

    invoice = InvoiceData.model_validate({

        **base_invoice,

        "total": "12000"

    })

    result = validator.validate(invoice)

    assert result.status == VerificationStatus.MISMATCH

    assert result.expected_total == Decimal("11800")

    assert result.difference == Decimal("200")

    assert result.requires_review is True

    print(result.model_dump_json(indent=4))

    print("TEST 2: PASSED")


    # --------------------------------------
    # TEST 3: MISSING TAX
    # --------------------------------------

    print("\n===== TEST 3: MISSING TAX =====")

    invoice = InvoiceData.model_validate({

        **base_invoice,

        "tax": None

    })

    result = validator.validate(invoice)

    assert result.status == VerificationStatus.INCOMPLETE

    assert result.expected_total is None

    assert result.missing_fields == ["tax"]

    assert result.difference is None

    assert result.requires_review is True

    print(result.model_dump_json(indent=4))

    print("TEST 3: PASSED")


    # --------------------------------------
    # TEST 4: ZERO TAX
    # --------------------------------------

    print("\n===== TEST 4: ZERO TAX =====")

    invoice = InvoiceData.model_validate({

        **base_invoice,

        "tax": "0",

        "total": "10000"

    })

    result = validator.validate(invoice)

    assert result.status == VerificationStatus.BALANCED

    assert result.difference == Decimal("0")

    assert result.missing_fields == []

    print(result.model_dump_json(indent=4))

    print("TEST 4: PASSED")


    # --------------------------------------
    # TEST 5: DECIMAL PRECISION
    # --------------------------------------

    print("\n===== TEST 5: DECIMAL PRECISION =====")

    invoice = InvoiceData.model_validate({

        **base_invoice,

        "subtotal": "0.1",

        "tax": "0.2",

        "total": "0.3"

    })

    result = validator.validate(invoice)

    assert result.status == VerificationStatus.BALANCED

    assert result.expected_total == Decimal("0.3")

    assert result.difference == Decimal("0")

    print(result.model_dump_json(indent=4))

    print("TEST 5: PASSED")


    # --------------------------------------
    # TEST 6: MISSING TOTAL
    # --------------------------------------

    print("\n===== TEST 6: MISSING TOTAL =====")

    invoice = InvoiceData.model_validate({

        **base_invoice,

        "total": None

    })

    result = validator.validate(invoice)

    assert result.status == VerificationStatus.INCOMPLETE

    assert result.expected_total == Decimal("11800")

    assert result.reported_total is None

    assert result.difference is None

    assert result.requires_review is True

    print(result.model_dump_json(indent=4))

    print("TEST 6: PASSED")


    # --------------------------------------
    # FINAL TEST SUMMARY
    # --------------------------------------

    print("\n" + "=" * 55)

    print("ALL 6 FINANCIAL VALIDATION TESTS PASSED")

    print("=" * 55)
