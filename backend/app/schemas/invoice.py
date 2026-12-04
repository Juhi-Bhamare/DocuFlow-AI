# ==========================================
# DOCUFLOW AI - INVOICE DATA MODEL
# ==========================================

import json

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError
)


# ==========================================
# 1. REUSABLE DATA TYPES
# ==========================================

# Text must contain at least one character.
NonEmptyText = Annotated[
    str,
    Field(min_length=1)
]


# Currency must contain exactly three
# uppercase English letters.
CurrencyCode = Annotated[
    str,
    Field(pattern=r"^[A-Z]{3}$")
]


# Financial amounts must be finite
# and greater than or equal to zero.
MoneyAmount = Annotated[
    Decimal,
    Field(
        ge=0,
        allow_inf_nan=False
    )
]


# ==========================================
# 2. INVOICE DATA MODEL
# ==========================================

class InvoiceData(BaseModel):
    """
    Represents information extracted
    from a standard invoice.

    Missing information is represented
    using None rather than invented values.
    """

    # Reject unexpected fields.
    # Remove leading and trailing whitespace.
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    invoice_number: NonEmptyText | None = Field(
        description=(
            "Unique invoice number. "
            "Return null if unavailable."
        )
    )

    vendor_name: NonEmptyText | None = Field(
        description=(
            "Name of the invoice issuer or supplier. "
            "Return null if unavailable."
        )
    )

    invoice_date: date | None = Field(
        description=(
            "Invoice issue date in YYYY-MM-DD format. "
            "Return null if unavailable."
        )
    )

    currency: CurrencyCode | None = Field(
        description=(
            "Three-letter currency code such as INR, USD or EUR. "
            "Return null if unavailable."
        )
    )

    subtotal: MoneyAmount | None = Field(
        description=(
            "Invoice amount before tax. "
            "Return null if unavailable."
        )
    )

    tax: MoneyAmount | None = Field(
        description=(
            "Total tax amount. "
            "Return null if unavailable."
        )
    )

    total: MoneyAmount | None = Field(
        description=(
            "Final invoice amount. "
            "Return null if unavailable."
        )
    )


# ==========================================
# 3. GENERATE JSON SCHEMA FOR OLLAMA
# ==========================================

def get_invoice_schema() -> dict:
    """
    Generate a JSON schema directly
    from the Pydantic invoice model.
    """

    return InvoiceData.model_json_schema()


# ==========================================
# 4. STANDALONE VALIDATION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 50)
    print("DOCUFLOW AI - INVOICE VALIDATION TEST")
    print("=" * 50)


    # --------------------------------------
    # TEST 1: VALID INVOICE
    # --------------------------------------

    print("\n===== TEST 1: VALID INVOICE =====")

    valid_invoice = {
        "invoice_number": "INV-001",
        "vendor_name": "ABC Technologies",
        "invoice_date": "2026-12-05",
        "currency": "INR",
        "subtotal": 10000,
        "tax": 1800,
        "total": 11800
    }

    invoice = InvoiceData.model_validate(
        valid_invoice
    )

    assert invoice.total == Decimal("11800")

    assert invoice.invoice_date == date(
        2026, 12, 5
    )

    print(invoice.model_dump_json(indent=4))

    print("TEST 1: PASSED")


    # --------------------------------------
    # TEST 2: INVALID FINANCIAL AMOUNT
    # --------------------------------------

    print("\n===== TEST 2: INVALID AMOUNT =====")

    invalid_invoice = {
        **valid_invoice,
        "total": -11800
    }

    try:

        InvoiceData.model_validate(
            invalid_invoice
        )

    except ValidationError:

        print("Negative amount correctly rejected.")
        print("TEST 2: PASSED")

    else:

        raise AssertionError(
            "Negative amount was incorrectly accepted."
        )


    # --------------------------------------
    # TEST 3: MISSING INFORMATION
    # --------------------------------------

    print("\n===== TEST 3: MISSING INFORMATION =====")

    incomplete_invoice = {
        "invoice_number": "INV-002",
        "vendor_name": "XYZ Solutions",
        "invoice_date": None,
        "currency": "INR",
        "subtotal": None,
        "tax": None,
        "total": 5000
    }

    incomplete_result = InvoiceData.model_validate(
        incomplete_invoice
    )

    assert incomplete_result.invoice_date is None

    assert incomplete_result.tax is None

    print(
        incomplete_result.model_dump_json(
            indent=4
        )
    )

    print("TEST 3: PASSED")


    # --------------------------------------
    # TEST 4: UNEXPECTED FIELD
    # --------------------------------------

    print("\n===== TEST 4: UNEXPECTED FIELD =====")

    unexpected_invoice = {
        **valid_invoice,
        "random_field": "Unexpected information"
    }

    try:

        InvoiceData.model_validate(
            unexpected_invoice
        )

    except ValidationError:

        print("Unexpected field correctly rejected.")
        print("TEST 4: PASSED")

    else:

        raise AssertionError(
            "Unexpected field was incorrectly accepted."
        )


    # --------------------------------------
    # TEST 5: INVALID DATE
    # --------------------------------------

    print("\n===== TEST 5: INVALID DATE =====")

    invalid_date_invoice = {
        **valid_invoice,
        "invoice_date": "2026-02-30"
    }

    try:

        InvoiceData.model_validate(
            invalid_date_invoice
        )

    except ValidationError:

        print("Invalid calendar date correctly rejected.")
        print("TEST 5: PASSED")

    else:

        raise AssertionError(
            "Invalid date was incorrectly accepted."
        )


    # --------------------------------------
    # TEST 6: JSON SCHEMA GENERATION
    # --------------------------------------

    print("\n===== TEST 6: JSON SCHEMA =====")

    schema = get_invoice_schema()

    assert schema["type"] == "object"

    assert len(schema["required"]) == 7

    assert schema["additionalProperties"] is False

    print(json.dumps(schema, indent=4))

    print("TEST 6: PASSED")


    # --------------------------------------
    # FINAL TEST SUMMARY
    # --------------------------------------

    print("\n" + "=" * 50)

    print("ALL 6 INVOICE VALIDATION TESTS PASSED")

    print("=" * 50)
