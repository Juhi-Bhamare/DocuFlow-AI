# ==========================================
# DOCUFLOW AI - RECEIPT DATA SCHEMA
# ==========================================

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

# Text fields cannot contain empty strings.

NonEmptyText = Annotated[
    str,
    Field(min_length=1)
]

# Monetary values must be finite
# and greater than or equal to zero.

Money = Annotated[
    Decimal,
    Field(ge=0, allow_inf_nan=False)
]

# Currency must follow the three-letter
# uppercase currency code format.

CurrencyCode = Annotated[
    str,
    Field(pattern=r"^[A-Z]{3}$")
]


# ==========================================
# 2. RECEIPT DATA MODEL
# ==========================================

class ReceiptData(BaseModel):
    """Structured information extracted from a receipt."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    receipt_number: NonEmptyText | None = Field(
        description=(
            "Explicit receipt number or transaction "
            "reference. Do not substitute a related "
            "invoice number. Null if unavailable."
        )
    )

    merchant_name: NonEmptyText | None = Field(
        description=(
            "Name of the merchant, business or person "
            "receiving payment. Null if unavailable."
        )
    )

    receipt_date: date | None = Field(
        description=(
            "Explicit receipt or payment date "
            "in YYYY-MM-DD format. Null if unavailable."
        )
    )

    currency: CurrencyCode | None = Field(
        description=(
            "Three-letter currency code supported "
            "by the receipt. Null if unavailable."
        )
    )

    subtotal: Money | None = Field(
        description=(
            "Explicit subtotal before tax. "
            "Do not calculate a missing subtotal."
        )
    )

    tax: Money | None = Field(
        description=(
            "Explicit tax amount. Do not assume "
            "zero tax when tax is not mentioned."
        )
    )

    total_paid: Money | None = Field(
        description=(
            "Explicit final amount paid for the "
            "transaction. Do not confuse it with "
            "cash tendered, change returned or "
            "an unpaid balance. Null if unavailable."
        )
    )

    payment_method: NonEmptyText | None = Field(
        description=(
            "Explicit payment method such as Cash, "
            "Card, UPI or Bank Transfer. "
            "Null if unavailable."
        )
    )


# ==========================================
# 3. JSON SCHEMA GENERATION
# ==========================================

def get_receipt_schema() -> dict:
    """Generate a JSON Schema for local AI inference."""

    return ReceiptData.model_json_schema()


# ==========================================
# 4. VALIDATION TEST HELPER
# ==========================================

def expect_validation_error(
    test_name: str,
    data: dict
):
    """Verify that invalid receipt data is rejected."""

    try:
        ReceiptData.model_validate(data)

    except ValidationError:
        print(f"{test_name}: PASSED")

    else:
        raise AssertionError(
            f"{test_name}: Invalid data was accepted."
        )


# ==========================================
# 5. STANDALONE SCHEMA TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)
    print("DOCUFLOW AI - RECEIPT SCHEMA TEST")
    print("=" * 60)

    sample_data = {
        "receipt_number": "REC-2026-001",
        "merchant_name": "The Corner Cafe",
        "receipt_date": "2026-12-05",
        "currency": "INR",
        "subtotal": "860.00",
        "tax": "43.00",
        "total_paid": "903.00",
        "payment_method": "Card"
    }

    # TEST 1: Complete valid receipt.

    print("\n===== TEST 1: COMPLETE RECEIPT =====")

    receipt = ReceiptData.model_validate(sample_data)

    assert receipt.total_paid == Decimal("903.00")
    assert receipt.tax == Decimal("43.00")
    assert receipt.receipt_date == date(2026, 12, 5)
    assert receipt.payment_method == "Card"

    print(receipt.model_dump_json(indent=4))
    print("TEST 1: PASSED")

    # TEST 2: Incomplete receipt.

    print("\n===== TEST 2: INCOMPLETE RECEIPT =====")

    incomplete = ReceiptData.model_validate({
        "receipt_number": None,
        "merchant_name": "Example Store",
        "receipt_date": None,
        "currency": "INR",
        "subtotal": None,
        "tax": None,
        "total_paid": "500.00",
        "payment_method": None
    })

    assert incomplete.tax is None
    assert incomplete.subtotal is None
    assert incomplete.receipt_number is None
    assert incomplete.total_paid == Decimal("500.00")

    print(incomplete.model_dump_json(indent=4))
    print("TEST 2: PASSED")

    # TEST 3: Explicit zero tax is valid.

    print("\n===== TEST 3: ZERO TAX =====")

    zero_tax = ReceiptData.model_validate({
        **sample_data,
        "subtotal": "500.00",
        "tax": "0.00",
        "total_paid": "500.00"
    })

    assert zero_tax.tax == Decimal("0.00")
    assert zero_tax.tax is not None

    print("TEST 3: PASSED")

    # TEST 4: Negative payment rejection.

    print("\n===== TEST 4: NEGATIVE PAYMENT =====")

    expect_validation_error(
        "TEST 4",
        {**sample_data, "total_paid": "-100.00"}
    )

    # TEST 5: Invalid calendar date.

    print("\n===== TEST 5: INVALID DATE =====")

    expect_validation_error(
        "TEST 5",
        {**sample_data, "receipt_date": "2026-02-30"}
    )

    # TEST 6: Invalid currency format.

    print("\n===== TEST 6: INVALID CURRENCY =====")

    expect_validation_error(
        "TEST 6",
        {**sample_data, "currency": "INDIAN RUPEES"}
    )

    # TEST 7: Blank merchant name.

    print("\n===== TEST 7: BLANK MERCHANT =====")

    expect_validation_error(
        "TEST 7",
        {**sample_data, "merchant_name": "   "}
    )

    # TEST 8: Non-finite monetary value.

    print("\n===== TEST 8: NON-FINITE AMOUNT =====")

    expect_validation_error(
        "TEST 8",
        {**sample_data, "total_paid": "Infinity"}
    )

    # TEST 9: Unexpected and missing fields.

    print("\n===== TEST 9: INVALID STRUCTURE =====")

    expect_validation_error(
        "Unexpected field",
        {**sample_data, "extra_field": "invalid"}
    )

    missing_field_data = sample_data.copy()
    del missing_field_data["payment_method"]

    expect_validation_error(
        "Missing required field",
        missing_field_data
    )

    print("TEST 9: PASSED")

    # TEST 10: JSON Schema generation.

    print("\n===== TEST 10: JSON SCHEMA =====")

    schema = get_receipt_schema()

    assert set(schema["required"]) == set(sample_data)
    assert len(schema["properties"]) == 8
    assert schema["additionalProperties"] is False

    print("JSON Schema Generated: True")
    print("Required Fields: 8")
    print("Additional Properties Allowed: False")
    print("TEST 10: PASSED")

    # FINAL SUMMARY

    print("\n" + "=" * 60)
    print("RECEIPT SCHEMA TEST SUMMARY")
    print("=" * 60)

    print("Tests Passed: 10/10")
    print("Supported Receipt Fields: 8")
    print("Complete Receipt Validation: PASSED")
    print("Incomplete Receipt Validation: PASSED")
    print("Financial Data Validation: PASSED")
    print("Invalid Data Rejection: PASSED")
    print("JSON Schema Generation: PASSED")

    print("\nALL 10 RECEIPT SCHEMA TESTS PASSED")
    print("=" * 60)
