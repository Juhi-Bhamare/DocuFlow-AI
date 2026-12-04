# DOCUFLOW AI - FINANCIAL IDENTITY FINGERPRINTING

import hashlib
import json
import unicodedata
import unittest

from decimal import Decimal

from ..schemas.invoice import InvoiceData
from ..schemas.receipt import ReceiptData


# ==========================================
# 1. CONFIGURATION
# ==========================================

IDENTITY_VERSION = "1.0"


class FinancialIdentityError(Exception):
    """Raised when an unsupported financial object is supplied."""


# ==========================================
# 2. NORMALIZATION HELPERS
# ==========================================

def normalize_business_name(name: str) -> str:
    """
    Normalize Unicode and repeated whitespace.

    Preserve case, punctuation and word order.
    """

    normalized = unicodedata.normalize("NFC", name)

    return " ".join(normalized.split())


def normalize_identifier(identifier: str) -> str:
    """
    Normalize Unicode and surrounding whitespace.

    Preserve case, punctuation and internal spaces.
    """

    return unicodedata.normalize("NFC", identifier).strip()


def normalize_amount(amount: Decimal) -> str:
    """
    Produce an exact, consistent monetary representation.

    Examples:
        500.00 and 500.0 produce the same representation.

    Avoid floating-point conversion and Decimal context
    rounding.
    """

    if not amount.is_finite() or amount < 0:
        raise FinancialIdentityError(
            "Financial amount must be finite and non-negative."
        )

    if amount.is_zero():
        return "0"

    parts = amount.as_tuple()

    digits = list(parts.digits)
    exponent = parts.exponent

    # Remove insignificant trailing zeros.
    while digits and digits[-1] == 0:
        digits.pop()
        exponent += 1

    coefficient = "".join(str(digit) for digit in digits)

    return f"{coefficient}e{exponent}"


# ==========================================
# 3. FINANCIAL IDENTITY SERVICE
# ==========================================

class FinancialIdentityService:

    def build_identity(
        self,
        document: InvoiceData | ReceiptData
    ) -> dict[str, str] | None:
        """
        Build a consistent financial identity.

        Return None when essential information is missing.
        """

        if isinstance(document, InvoiceData):

            document_type = "invoice"
            reference = document.invoice_number
            business_name = document.vendor_name
            document_date = document.invoice_date
            currency = document.currency
            amount = document.total

        elif isinstance(document, ReceiptData):

            document_type = "receipt"
            reference = document.receipt_number
            business_name = document.merchant_name
            document_date = document.receipt_date
            currency = document.currency
            amount = document.total_paid

        else:

            raise FinancialIdentityError(
                "Only InvoiceData and ReceiptData are supported."
            )

        # Never generate an identity from missing fields.
        if any(
            value is None
            for value in (
                reference,
                business_name,
                document_date,
                currency,
                amount
            )
        ):
            return None

        reference = normalize_identifier(reference)

        business_name = normalize_business_name(
            business_name
        )

        if not reference or not business_name:
            return None

        return {
            "version": IDENTITY_VERSION,
            "document_type": document_type,
            "reference": reference,
            "business_name": business_name,
            "document_date": document_date.isoformat(),
            "currency": currency,
            "amount": normalize_amount(amount)
        }

    def calculate_fingerprint(
        self,
        document: InvoiceData | ReceiptData
    ) -> str | None:
        """Generate a SHA-256 financial fingerprint."""

        identity = self.build_identity(document)

        if identity is None:
            return None

        # Sorting keys ensures consistent field ordering.
        serialized = json.dumps(
            identity,
            sort_keys=True,
            ensure_ascii=True,
            separators=(",", ":")
        )

        return hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

class FinancialIdentityTests(unittest.TestCase):

    def setUp(self):

        self.service = FinancialIdentityService()

        self.invoice_data = {
            "invoice_number": "INV-101",
            "vendor_name": "ABC Technologies",
            "invoice_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "1000.00",
            "tax": "180.00",
            "total": "1180.00"
        }

        self.receipt_data = {
            "receipt_number": "INV-101",
            "merchant_name": "ABC Technologies",
            "receipt_date": "2026-12-05",
            "currency": "INR",
            "subtotal": "1000.00",
            "tax": "180.00",
            "total_paid": "1180.00",
            "payment_method": "UPI"
        }

    def invoice(self, **updates):

        return InvoiceData.model_validate({
            **self.invoice_data,
            **updates
        })

    def receipt(self, **updates):

        return ReceiptData.model_validate({
            **self.receipt_data,
            **updates
        })

    def fingerprint(self, document):

        return self.service.calculate_fingerprint(document)

    def test_valid_invoice_fingerprint(self):

        result = self.fingerprint(self.invoice())

        self.assertRegex(result, r"^[0-9a-f]{64}$")

    def test_valid_receipt_fingerprint(self):

        result = self.fingerprint(self.receipt())

        self.assertRegex(result, r"^[0-9a-f]{64}$")

    def test_identical_invoices(self):

        self.assertEqual(
            self.fingerprint(self.invoice()),
            self.fingerprint(self.invoice())
        )

    def test_business_whitespace_normalization(self):

        self.assertEqual(
            self.fingerprint(self.invoice()),
            self.fingerprint(
                self.invoice(
                    vendor_name="  ABC   Technologies  "
                )
            )
        )

    def test_equivalent_decimal_amounts(self):

        original = self.fingerprint(self.invoice())

        for amount in ["1180", "1180.0", "1180.000"]:

            with self.subTest(amount=amount):

                self.assertEqual(
                    original,
                    self.fingerprint(
                        self.invoice(total=amount)
                    )
                )

    def test_different_invoice_identity_fields(self):

        original = self.fingerprint(self.invoice())

        changes = {
            "invoice_number": "INV-102",
            "vendor_name": "XYZ Technologies",
            "invoice_date": "2026-12-06",
            "currency": "USD",
            "total": "1180.01"
        }

        for field, value in changes.items():

            with self.subTest(field=field):

                modified = self.invoice(
                    **{field: value}
                )

                self.assertNotEqual(
                    original,
                    self.fingerprint(modified)
                )

    def test_different_receipt_identity_fields(self):

        original = self.fingerprint(self.receipt())

        changes = {
            "receipt_number": "REC-102",
            "merchant_name": "XYZ Store",
            "receipt_date": "2026-12-06",
            "currency": "EUR",
            "total_paid": "1180.01"
        }

        for field, value in changes.items():

            with self.subTest(field=field):

                modified = self.receipt(
                    **{field: value}
                )

                self.assertNotEqual(
                    original,
                    self.fingerprint(modified)
                )

    def test_document_category_separation(self):

        self.assertNotEqual(
            self.fingerprint(self.invoice()),
            self.fingerprint(self.receipt())
        )

    def test_missing_invoice_identity_fields(self):

        fields = [
            "invoice_number",
            "vendor_name",
            "invoice_date",
            "currency",
            "total"
        ]

        for field in fields:

            with self.subTest(field=field):

                self.assertIsNone(
                    self.fingerprint(
                        self.invoice(**{field: None})
                    )
                )

    def test_missing_receipt_identity_fields(self):

        fields = [
            "receipt_number",
            "merchant_name",
            "receipt_date",
            "currency",
            "total_paid"
        ]

        for field in fields:

            with self.subTest(field=field):

                self.assertIsNone(
                    self.fingerprint(
                        self.receipt(**{field: None})
                    )
                )

    def test_non_identity_fields_do_not_change_hash(self):

        # Subtotal and tax are not identity fields.
        modified = self.invoice(
            subtotal="1100.00",
            tax="80.00"
        )

        self.assertEqual(
            self.fingerprint(self.invoice()),
            self.fingerprint(modified)
        )

        # Payment method is not an identity field.
        modified_receipt = self.receipt(
            payment_method="Cash"
        )

        self.assertEqual(
            self.fingerprint(self.receipt()),
            self.fingerprint(modified_receipt)
        )

    def test_identifier_case_preservation(self):

        self.assertNotEqual(
            self.fingerprint(self.invoice()),
            self.fingerprint(
                self.invoice(invoice_number="inv-101")
            )
        )

    def test_identifier_punctuation_preservation(self):

        self.assertNotEqual(
            self.fingerprint(self.invoice()),
            self.fingerprint(
                self.invoice(invoice_number="INV101")
            )
        )

    def test_unicode_business_normalization(self):

        first = self.invoice(
            vendor_name="Caf\u00e9"
        )

        second = self.invoice(
            vendor_name="Cafe\u0301"
        )

        self.assertEqual(
            self.fingerprint(first),
            self.fingerprint(second)
        )

    def test_decimal_precision_preservation(self):

        first = Decimal(
            "123456789012345678901234567890.01"
        )

        second = Decimal(
            "123456789012345678901234567890.02"
        )

        self.assertNotEqual(
            normalize_amount(first),
            normalize_amount(second)
        )

    def test_zero_amount_normalization(self):

        self.assertEqual(
            normalize_amount(Decimal("0.00")),
            normalize_amount(Decimal("0"))
        )

        self.assertRegex(
            self.fingerprint(self.invoice(total="0.00")),
            r"^[0-9a-f]{64}$"
        )

    def test_unsupported_input(self):

        with self.assertRaisesRegex(
            FinancialIdentityError,
            "Only InvoiceData and ReceiptData"
        ):

            self.fingerprint({"total": 1180})


# ==========================================
# 5. RUN TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - FINANCIAL IDENTITY TEST")
    print("=" * 65, flush=True)

    unittest.main(verbosity=2)
