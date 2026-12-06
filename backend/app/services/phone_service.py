# DOCUFLOW AI - INTERNATIONAL PHONE VALIDATION SERVICE

import re

import phonenumbers

from phonenumbers import (
    PhoneNumberFormat,
    PhoneNumberType,
    NumberParseException
)


# ==========================================
# 1. PHONE VALIDATION CONFIGURATION
# ==========================================

MAX_RAW_PHONE_LENGTH = 64

# E.164 permits a maximum of 15 digits,
# excluding the leading plus sign.

MAX_PHONE_LENGTH = 16

ALLOWED_PHONE_TYPES = {
    PhoneNumberType.MOBILE,
    PhoneNumberType.FIXED_LINE_OR_MOBILE
}

PHONE_INPUT_PATTERN = re.compile(
    r"\+[0-9][0-9 ()-]*"
)

E164_PATTERN = re.compile(
    r"\+[1-9][0-9]{1,14}"
)


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class PhoneValidationError(ValueError):
    """Raised when a mobile number is invalid."""


# ==========================================
# 3. PHONE NUMBER NORMALIZATION
# ==========================================

def normalize_phone_number(phone_number: str) -> str:

    """Validate and normalize a mobile number to E.164."""

    # Reject unsupported input types.

    if not isinstance(phone_number, str):

        raise PhoneValidationError(
            "Phone number must be a string."
        )

    # Reject excessively large input.

    if len(phone_number) > MAX_RAW_PHONE_LENGTH:

        raise PhoneValidationError(
            "Phone number is too long."
        )

    # Reject control characters.

    if any(
        ord(character) < 32
        or ord(character) == 127
        for character in phone_number
    ):

        raise PhoneValidationError(
            "Phone number contains invalid characters."
        )

    # Remove accidental surrounding spaces.

    cleaned_number = phone_number.strip(" ")

    if not cleaned_number:

        raise PhoneValidationError(
            "Phone number is required."
        )

    # Require an explicit international country code.

    if not cleaned_number.startswith("+"):

        raise PhoneValidationError(
            "Phone number must include a country code."
        )

    # Reject letters, extensions and unsupported symbols.

    if PHONE_INPUT_PATTERN.fullmatch(cleaned_number) is None:

        raise PhoneValidationError(
            "Invalid phone number format."
        )

    # Parse the international phone number.
    # No default country is assumed.

    try:

        parsed_number = phonenumbers.parse(
            cleaned_number,
            None
        )

    except NumberParseException:

        raise PhoneValidationError(
            "Invalid phone number."
        ) from None

    # Extensions are not supported.

    if parsed_number.extension:

        raise PhoneValidationError(
            "Phone extensions are not supported."
        )

    # Check whether the number has a possible length.

    if not phonenumbers.is_possible_number(parsed_number):

        raise PhoneValidationError(
            "Invalid phone number length."
        )

    # Check the country's numbering plan.

    if not phonenumbers.is_valid_number(parsed_number):

        raise PhoneValidationError(
            "Invalid phone number."
        )

    # Accept mobile numbers and numbering plans
    # where fixed-line and mobile types overlap.

    number_type = phonenumbers.number_type(
        parsed_number
    )

    if number_type not in ALLOWED_PHONE_TYPES:

        raise PhoneValidationError(
            "A supported mobile number is required."
        )

    # Convert to the standardized E.164 format.

    normalized = phonenumbers.format_number(
        parsed_number,
        PhoneNumberFormat.E164
    )

    # Validate the final database representation.

    if (
        len(normalized) > MAX_PHONE_LENGTH
        or E164_PATTERN.fullmatch(normalized) is None
    ):

        raise PhoneValidationError(
            "Unsupported phone number format."
        )

    return normalized


# ==========================================
# 4. PHONE COUNTRY DETECTION
# ==========================================

def get_phone_region(phone_number: str) -> str | None:

    """Return the numbering-plan region when identifiable."""

    normalized = normalize_phone_number(
        phone_number
    )

    parsed = phonenumbers.parse(
        normalized,
        None
    )

    return phonenumbers.region_code_for_number(
        parsed
    )


# ==========================================
# 5. AUTOMATED PHONE SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from unittest.mock import patch


    class PhoneServiceTests(unittest.TestCase):

        @classmethod
        def setUpClass(cls):

            cls.indian_number = (
                phonenumbers.example_number_for_type(
                    "IN",
                    PhoneNumberType.MOBILE
                )
            )

            cls.indian_e164 = phonenumbers.format_number(
                cls.indian_number,
                PhoneNumberFormat.E164
            )

        def test_valid_indian_mobile_number(self):

            self.assertEqual(
                normalize_phone_number(self.indian_e164),
                self.indian_e164
            )

        def test_international_mobile_numbers(self):

            for region in ("IN", "US", "GB", "DE", "AU"):

                with self.subTest(region=region):

                    example = (
                        phonenumbers.example_number_for_type(
                            region,
                            PhoneNumberType.MOBILE
                        )
                    )

                    formatted = phonenumbers.format_number(
                        example,
                        PhoneNumberFormat.E164
                    )

                    self.assertEqual(
                        normalize_phone_number(formatted),
                        formatted
                    )

        def test_international_format_normalization(self):

            formatted = phonenumbers.format_number(
                self.indian_number,
                PhoneNumberFormat.INTERNATIONAL
            )

            self.assertEqual(
                normalize_phone_number(formatted),
                self.indian_e164
            )

        def test_hyphenated_format_normalization(self):

            formatted = phonenumbers.format_number(
                self.indian_number,
                PhoneNumberFormat.INTERNATIONAL
            )

            formatted = formatted.replace(" ", "-")

            self.assertEqual(
                normalize_phone_number(formatted),
                self.indian_e164
            )

        def test_surrounding_spaces_removed(self):

            self.assertEqual(
                normalize_phone_number(
                    f"  {self.indian_e164}  "
                ),
                self.indian_e164
            )

        def test_normalization_is_idempotent(self):

            normalized = normalize_phone_number(
                self.indian_e164
            )

            self.assertEqual(
                normalize_phone_number(normalized),
                normalized
            )

        def test_country_region_detection(self):

            self.assertEqual(
                get_phone_region(self.indian_e164),
                "IN"
            )

        def test_missing_country_code_rejected(self):

            national_number = str(
                self.indian_number.national_number
            )

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number(national_number)

        def test_invalid_input_types(self):

            for value in (None, 1234567890, [], {}, b"123"):

                with self.assertRaises(
                    PhoneValidationError
                ):

                    normalize_phone_number(value)

        def test_blank_phone_number_rejected(self):

            for value in ("", " ", "   "):

                with self.assertRaises(
                    PhoneValidationError
                ):

                    normalize_phone_number(value)

        def test_invalid_country_code_rejected(self):

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number("+999123456789")

        def test_invalid_number_length_rejected(self):

            for value in (
                "+9112345",
                "+91" + "1" * 30
            ):

                with self.assertRaises(
                    PhoneValidationError
                ):

                    normalize_phone_number(value)

        def test_invalid_numbering_plan_rejected(self):

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number("+910000000000")

        def test_alphabetic_characters_rejected(self):

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number("+91ABC1234567")

        def test_control_characters_rejected(self):

            for character in (
                "\n",
                "\r",
                "\t",
                "\x00",
                "\x7f"
            ):

                with self.assertRaises(
                    PhoneValidationError
                ):

                    normalize_phone_number(
                        self.indian_e164 + character
                    )

        def test_phone_extension_rejected(self):

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number(
                    self.indian_e164 + " ext 123"
                )

        def test_landline_rejected(self):

            landline = (
                phonenumbers.example_number_for_type(
                    "GB",
                    PhoneNumberType.FIXED_LINE
                )
            )

            formatted = phonenumbers.format_number(
                landline,
                PhoneNumberFormat.E164
            )

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number(formatted)

        def test_fixed_line_or_mobile_supported(self):

            with patch(
                "phonenumbers.number_type",
                return_value=(
                    PhoneNumberType.FIXED_LINE_OR_MOBILE
                )
            ):

                self.assertEqual(
                    normalize_phone_number(self.indian_e164),
                    self.indian_e164
                )

        def test_excessive_raw_length_rejected(self):

            with self.assertRaises(
                PhoneValidationError
            ):

                normalize_phone_number("+" + "1" * 100)

        def test_private_input_not_exposed(self):

            private_value = "PRIVATE_INVALID_PHONE"

            with self.assertRaises(
                PhoneValidationError
            ) as captured:

                normalize_phone_number(private_value)

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )

        def test_database_phone_length_limit(self):

            with patch(
                "phonenumbers.format_number",
                return_value="+" + "1" * 16
            ):

                with self.assertRaises(
                    PhoneValidationError
                ):

                    normalize_phone_number(self.indian_e164)


    unittest.main(verbosity=2)