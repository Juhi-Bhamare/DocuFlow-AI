# ==========================================
# DOCUFLOW AI - DOCUMENT CLASSIFICATION SCHEMA
# ==========================================

from enum import Enum
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError
)


# ==========================================
# 1. SUPPORTED DOCUMENT TYPES
# ==========================================

class DocumentType(str, Enum):
    """Document categories supported by our MVP."""

    INVOICE = "invoice"
    RECEIPT = "receipt"
    OTHER = "other"
    UNKNOWN = "unknown"


# ==========================================
# 2. EVIDENCE TEXT TYPE
# ==========================================

# Each evidence item must contain meaningful text.
# Empty strings and excessively long strings
# are not permitted.

EvidenceText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=300
    )
]


# ==========================================
# 3. CLASSIFICATION RESULT SCHEMA
# ==========================================

class DocumentClassification(BaseModel):
    """Structured classification returned by our AI."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    document_type: DocumentType = Field(
        description=(
            "The category of the supplied document: "
            "invoice, receipt, other, or unknown."
        )
    )

    reason: str = Field(
        min_length=1,
        max_length=500,
        description=(
            "A concise explanation of why the "
            "document belongs to the selected category."
        )
    )

    evidence: list[EvidenceText] = Field(
        min_length=0,
        max_length=5,
        description=(
            "Exact excerpts from the document that "
            "support the classification. "
            "Use an empty list if no reliable "
            "supporting evidence is available."
        )
    )


# ==========================================
# 4. GENERATE JSON SCHEMA
# ==========================================

def get_classification_schema() -> dict:
    """
    Generate a JSON Schema that can be supplied
    to our local language model.
    """

    return DocumentClassification.model_json_schema()


# ==========================================
# 5. VALIDATION TEST HELPER
# ==========================================

def expect_validation_error(
    test_name: str,
    data: dict
):
    """Verify that invalid classification data is rejected."""

    try:
        DocumentClassification.model_validate(data)

    except ValidationError:
        print(f"{test_name}: PASSED")

    else:
        raise AssertionError(
            f"{test_name}: Invalid data was accepted."
        )


# ==========================================
# 6. STANDALONE SCHEMA TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)
    print("DOCUFLOW AI - DOCUMENT CLASSIFICATION SCHEMA TEST")
    print("=" * 60)

    # --------------------------------------
    # TEST 1: VALID INVOICE CLASSIFICATION
    # --------------------------------------

    print("\n===== TEST 1: VALID INVOICE =====")

    invoice_data = {
        "document_type": "invoice",
        "reason": "The document requests payment for services.",
        "evidence": [
            "Invoice Number: INV-001",
            "Total Amount: 11800.00"
        ]
    }

    invoice = DocumentClassification.model_validate(
        invoice_data
    )

    assert invoice.document_type == DocumentType.INVOICE

    assert len(invoice.evidence) == 2

    print(invoice.model_dump_json(indent=4))
    print("TEST 1: PASSED")

    # --------------------------------------
    # TEST 2: VALID RECEIPT CLASSIFICATION
    # --------------------------------------

    print("\n===== TEST 2: VALID RECEIPT =====")

    receipt = DocumentClassification(
        document_type=DocumentType.RECEIPT,
        reason="The document confirms payment received.",
        evidence=[
            "Receipt Number: REC-001",
            "Payment Received: 500.00"
        ]
    )

    assert receipt.document_type == DocumentType.RECEIPT

    print(receipt.model_dump_json(indent=4))
    print("TEST 2: PASSED")

    # --------------------------------------
    # TEST 3: OTHER DOCUMENT TYPE
    # --------------------------------------

    print("\n===== TEST 3: OTHER DOCUMENT =====")

    other = DocumentClassification(
        document_type=DocumentType.OTHER,
        reason="The document describes employment history.",
        evidence=[
            "Work Experience",
            "Education"
        ]
    )

    assert other.document_type == DocumentType.OTHER

    print(other.model_dump_json(indent=4))
    print("TEST 3: PASSED")

    # --------------------------------------
    # TEST 4: UNKNOWN DOCUMENT TYPE
    # --------------------------------------

    print("\n===== TEST 4: UNKNOWN DOCUMENT =====")

    unknown = DocumentClassification(
        document_type=DocumentType.UNKNOWN,
        reason="Insufficient information for classification.",
        evidence=[]
    )

    assert unknown.document_type == DocumentType.UNKNOWN
    assert unknown.evidence == []

    print(unknown.model_dump_json(indent=4))
    print("TEST 4: PASSED")

    # --------------------------------------
    # TEST 5: UNSUPPORTED DOCUMENT CATEGORY
    # --------------------------------------

    print("\n===== TEST 5: INVALID CATEGORY =====")

    expect_validation_error(
        "TEST 5",
        {
            **invoice_data,
            "document_type": "random_category"
        }
    )

    # --------------------------------------
    # TEST 6: EMPTY EXPLANATION
    # --------------------------------------

    print("\n===== TEST 6: EMPTY REASON =====")

    expect_validation_error(
        "TEST 6",
        {
            **invoice_data,
            "reason": "   "
        }
    )

    # --------------------------------------
    # TEST 7: INVALID EVIDENCE
    # --------------------------------------

    print("\n===== TEST 7: EMPTY EVIDENCE ITEM =====")

    expect_validation_error(
        "TEST 7",
        {
            **invoice_data,
            "evidence": ["   "]
        }
    )

    # --------------------------------------
    # TEST 8: EXCESSIVE EVIDENCE ITEMS
    # --------------------------------------

    print("\n===== TEST 8: TOO MUCH EVIDENCE =====")

    expect_validation_error(
        "TEST 8",
        {
            **invoice_data,
            "evidence": [
                "Evidence 1",
                "Evidence 2",
                "Evidence 3",
                "Evidence 4",
                "Evidence 5",
                "Evidence 6"
            ]
        }
    )

    # --------------------------------------
    # TEST 9: UNEXPECTED AI FIELD
    # --------------------------------------

    print("\n===== TEST 9: EXTRA FIELD =====")

    expect_validation_error(
        "TEST 9",
        {
            **invoice_data,
            "unexpected_field": "invalid"
        }
    )

    # --------------------------------------
    # TEST 10: JSON SCHEMA GENERATION
    # --------------------------------------

    print("\n===== TEST 10: JSON SCHEMA =====")

    schema = get_classification_schema()

    assert set(schema["required"]) == {
        "document_type",
        "reason",
        "evidence"
    }

    assert schema["additionalProperties"] is False

    assert set(
        schema["$defs"]["DocumentType"]["enum"]
    ) == {
        "invoice",
        "receipt",
        "other",
        "unknown"
    }

    print("JSON Schema Generated: True")
    print("Supported Categories: 4")
    print("Required Fields: 3")
    print("TEST 10: PASSED")

    # --------------------------------------
    # FINAL SUMMARY
    # --------------------------------------

    print("\n" + "=" * 60)
    print("DOCUMENT CLASSIFICATION SCHEMA SUMMARY")
    print("=" * 60)

    print("Tests Passed: 10/10")
    print("Invoice Category: PASSED")
    print("Receipt Category: PASSED")
    print("Other Category: PASSED")
    print("Unknown Category: PASSED")
    print("Invalid Data Rejection: PASSED")
    print("JSON Schema Generation: PASSED")

    print("\nALL 10 CLASSIFICATION SCHEMA TESTS PASSED")
    print("=" * 60)
