# DOCUFLOW AI - EMAIL VALIDATION SERVICE

from email_validator import (
    validate_email,
    EmailNotValidError
)


# ==========================================
# 1. EMAIL CONFIGURATION
# ==========================================

MAX_EMAIL_LENGTH = 254
MAX_RAW_EMAIL_LENGTH = 1024


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class EmailValidationError(ValueError):
    """Raised when an email address is invalid."""


# ==========================================
# 3. EMAIL NORMALIZATION
# ==========================================

def normalize_email(email: str) -> str:

    """Validate and normalize an account email address."""

    # Reject unsupported input types.

    if not isinstance(email, str):

        raise EmailValidationError(
            "Email address must be a string."
        )

    # Reject excessively large input before validation.

    if len(email) > MAX_RAW_EMAIL_LENGTH:

        raise EmailValidationError(
            "Email address is too long."
        )

    # Reject control characters such as newline,
    # carriage return, null and tab.

    if any(
        ord(character) < 32
        or ord(character) == 127
        for character in email
    ):

        raise EmailValidationError(
            "Email address contains invalid characters."
        )

    # Remove accidental surrounding spaces.

    cleaned_email = email.strip(" ")

    if not cleaned_email:

        raise EmailValidationError(
            "Email address is required."
        )

    # Validate the email using the installed library.
    # Disable DNS lookups to keep validation local.
    # Reject internationalized mailbox names for now.

    try:

        validated = validate_email(
            cleaned_email,
            check_deliverability=False,
            allow_smtputf8=False,
            allow_display_name=False,
            allow_quoted_local=False,
            allow_domain_literal=False
        )

    except (EmailNotValidError, UnicodeError):

        # Never expose the submitted email or the
        # library's raw validation error.

        raise EmailValidationError(
            "Invalid email address."
        ) from None

    # Use the ASCII representation so international
    # domain names have a consistent stored identity.

    ascii_email = validated.ascii_email

    if not ascii_email or not ascii_email.isascii():

        raise EmailValidationError(
            "Unsupported email address."
        )

    # DocuFlow account identities are case-insensitive.

    normalized = ascii_email.lower()

    # Match the existing PostgreSQL VARCHAR(254) column.

    if len(normalized) > MAX_EMAIL_LENGTH:

        raise EmailValidationError(
            "Email address exceeds the permitted length."
        )

    return normalized


# ==========================================
# 4. AUTOMATED EMAIL SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from types import SimpleNamespace
    from unittest.mock import patch


    class EmailServiceTests(unittest.TestCase):

        def test_valid_email(self):

            self.assertEqual(
                normalize_email("customer@example.com"),
                "customer@example.com"
            )

        def test_case_insensitive_normalization(self):

            for email in (
                "Customer@example.com",
                "customer@EXAMPLE.COM",
                "CUSTOMER@EXAMPLE.COM"
            ):

                self.assertEqual(
                    normalize_email(email),
                    "customer@example.com"
                )

        def test_surrounding_spaces_removed(self):

            self.assertEqual(
                normalize_email("  customer@example.com  "),
                "customer@example.com"
            )

        def test_plus_address_preserved(self):

            self.assertEqual(
                normalize_email("Customer+Work@example.com"),
                "customer+work@example.com"
            )

        def test_dots_preserved(self):

            self.assertEqual(
                normalize_email("first.last@example.com"),
                "first.last@example.com"
            )

        def test_international_domain_normalization(self):

            self.assertEqual(
                normalize_email("Customer@b\u00fccher.de"),
                "customer@xn--bcher-kva.de"
            )

        def test_equivalent_domain_identity(self):

            unicode_email = normalize_email(
                "customer@b\u00fccher.de"
            )

            ascii_email = normalize_email(
                "customer@xn--bcher-kva.de"
            )

            self.assertEqual(
                unicode_email,
                ascii_email
            )

        def test_normalization_is_idempotent(self):

            normalized = normalize_email(
                "  CUSTOMER@EXAMPLE.COM  "
            )

            self.assertEqual(
                normalize_email(normalized),
                normalized
            )

        def test_invalid_email_syntax(self):

            for email in (
                "customer",
                "customer@@example.com",
                "@example.com",
                "customer@",
                "first..last@example.com",
                "first last@example.com"
            ):

                with self.assertRaises(
                    EmailValidationError
                ):

                    normalize_email(email)

        def test_invalid_input_types(self):

            for email in (
                None,
                12345,
                [],
                {},
                b"customer@example.com"
            ):

                with self.assertRaises(
                    EmailValidationError
                ):

                    normalize_email(email)

        def test_blank_email_rejected(self):

            for email in ("", " ", "    "):

                with self.assertRaises(
                    EmailValidationError
                ):

                    normalize_email(email)

        def test_control_characters_rejected(self):

            for character in (
                "\n",
                "\r",
                "\t",
                "\x00",
                "\x7f"
            ):

                with self.assertRaises(
                    EmailValidationError
                ):

                    normalize_email(
                        character + "customer@example.com"
                    )

        def test_excessive_raw_length_rejected(self):

            email = "a" * 1025 + "@example.com"

            with self.assertRaises(
                EmailValidationError
            ):

                normalize_email(email)

        def test_database_length_limit(self):

            # Simulate an unexpectedly long result
            # from the external validation library.

            result = SimpleNamespace(
                ascii_email="a" * 255
            )

            with patch(
                f"{__name__}.validate_email",
                return_value=result
            ):

                with self.assertRaises(
                    EmailValidationError
                ):

                    normalize_email(
                        "customer@example.com"
                    )

        def test_international_mailbox_rejected(self):

            with self.assertRaises(
                EmailValidationError
            ):

                normalize_email(
                    "\u091c\u0941\u0939\u0940@example.com"
                )

        def test_display_name_rejected(self):

            with self.assertRaises(
                EmailValidationError
            ):

                normalize_email(
                    "Customer <customer@example.com>"
                )

        def test_domain_literal_rejected(self):

            with self.assertRaises(
                EmailValidationError
            ):

                normalize_email(
                    "customer@[127.0.0.1]"
                )

        def test_private_input_not_exposed(self):

            with self.assertRaises(
                EmailValidationError
            ) as captured:

                normalize_email(
                    "PRIVATE_INVALID_EMAIL"
                )

            self.assertNotIn(
                "PRIVATE_INVALID_EMAIL",
                str(captured.exception)
            )

        def test_dns_validation_disabled(self):

            result = SimpleNamespace(
                ascii_email="customer@example.com"
            )

            with patch(
                f"{__name__}.validate_email",
                return_value=result
            ) as mocked_validator:

                normalize_email(
                    "customer@example.com"
                )

                self.assertFalse(
                    mocked_validator.call_args.kwargs[
                        "check_deliverability"
                    ]
                )

        def test_internal_development_email_rejected(self):

            with self.assertRaises(
                EmailValidationError
            ):

                normalize_email(
                    "developer@docuflow.local"
                )


    unittest.main(verbosity=2)