# DOCUFLOW AI - NORMALIZED TEXT HASHING SERVICE

import hashlib
import unicodedata
import unittest


# ==========================================
# 1. NORMALIZATION VERSION
# ==========================================

# Store the version alongside text fingerprints
# when persistent storage is introduced.
NORMALIZATION_VERSION = "1.0"


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class TextHashError(Exception):
    """Raised when document text cannot be hashed."""


# ==========================================
# 3. TEXT HASHING SERVICE
# ==========================================

class TextHasher:

    def normalize_text(self, document_text: str) -> str:
        """
        Normalize document text conservatively.

        Preserve case, numbers, punctuation,
        currency symbols and word order.
        """

        if not isinstance(document_text, str):
            raise TextHashError(
                "Document text must be a string."
            )

        # Normalize equivalent Unicode representations.
        normalized = unicodedata.normalize(
            "NFC",
            document_text
        )

        # Collapse repeated whitespace, tabs and newlines.
        normalized = " ".join(normalized.split())

        if not normalized:
            raise TextHashError(
                "Document text cannot be empty."
            )

        return normalized

    def calculate_hash(self, document_text: str) -> str:
        """Generate the SHA-256 hash of normalized text."""

        normalized = self.normalize_text(document_text)

        try:
            encoded_text = normalized.encode("utf-8")

        except UnicodeEncodeError as exc:
            raise TextHashError(
                "Document text contains invalid Unicode."
            ) from exc

        return hashlib.sha256(encoded_text).hexdigest()


# ==========================================
# 4. AUTOMATED TESTS
# ==========================================

class TextHasherTests(unittest.TestCase):

    def setUp(self):
        self.hasher = TextHasher()

    def test_known_sha256_value(self):

        expected = (
            "ba7816bf8f01cfea414140de5dae2223"
            "b00361a396177a9cb410ff61f20015ad"
        )

        self.assertEqual(
            self.hasher.calculate_hash("abc"),
            expected
        )

    def test_whitespace_normalization(self):

        original = (
            "Invoice: INV-101\n"
            "Vendor: ABC Ltd\n"
            "Total: 5000.00"
        )

        reformatted = (
            "  Invoice:  INV-101\r\n\n"
            "Vendor:\tABC Ltd\n\n"
            "Total:   5000.00  "
        )

        self.assertEqual(
            self.hasher.calculate_hash(original),
            self.hasher.calculate_hash(reformatted)
        )

    def test_normalized_text_output(self):

        original = "  Invoice:\tINV-101\n\nTotal: 5000  "

        expected = "Invoice: INV-101 Total: 5000"

        self.assertEqual(
            self.hasher.normalize_text(original),
            expected
        )

    def test_unicode_normalization(self):

        # These strings represent the same visible word.
        first = "Caf\u00e9"
        second = "Cafe\u0301"

        self.assertEqual(
            self.hasher.calculate_hash(first),
            self.hasher.calculate_hash(second)
        )

    def test_different_financial_amounts(self):

        first = "Total: 5000.00"
        second = "Total: 5001.00"

        self.assertNotEqual(
            self.hasher.calculate_hash(first),
            self.hasher.calculate_hash(second)
        )

    def test_different_invoice_numbers(self):

        first = "Invoice: INV-101"
        second = "Invoice: INV-102"

        self.assertNotEqual(
            self.hasher.calculate_hash(first),
            self.hasher.calculate_hash(second)
        )

    def test_decimal_punctuation_preserved(self):

        self.assertNotEqual(
            self.hasher.calculate_hash("500.00"),
            self.hasher.calculate_hash("50000")
        )

    def test_currency_symbols_preserved(self):

        self.assertNotEqual(
            self.hasher.calculate_hash("Total: ₹500"),
            self.hasher.calculate_hash("Total: $500")
        )

    def test_case_preserved(self):

        self.assertNotEqual(
            self.hasher.calculate_hash("INV-ABC"),
            self.hasher.calculate_hash("INV-abc")
        )

    def test_word_order_preserved(self):

        self.assertNotEqual(
            self.hasher.calculate_hash("ABC Technologies"),
            self.hasher.calculate_hash("Technologies ABC")
        )

    def test_multilingual_text(self):

        hindi = "कुल राशि: ₹5000"
        marathi = "एकूण रक्कम: ₹5000"

        self.assertRegex(
            self.hasher.calculate_hash(hindi),
            r"^[0-9a-f]{64}$"
        )

        self.assertNotEqual(
            self.hasher.calculate_hash(hindi),
            self.hasher.calculate_hash(marathi)
        )

    def test_empty_text_rejection(self):

        for text in ["", "   ", "\n\t"]:

            with self.subTest(text=text):

                with self.assertRaisesRegex(
                    TextHashError,
                    "cannot be empty"
                ):
                    self.hasher.calculate_hash(text)

    def test_invalid_input_rejection(self):

        for value in [None, 123, [], b"invoice"]:

            with self.subTest(value=value):

                with self.assertRaisesRegex(
                    TextHashError,
                    "must be a string"
                ):
                    self.hasher.calculate_hash(value)

    def test_invalid_unicode_rejection(self):

        with self.assertRaisesRegex(
            TextHashError,
            "invalid Unicode"
        ):
            self.hasher.calculate_hash("\ud800")


# ==========================================
# 5. RUN TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 60)
    print("DOCUFLOW AI - TEXT HASHING SERVICE TEST")
    print("=" * 60, flush=True)

    unittest.main(verbosity=2)
