# DOCUFLOW AI - USER PROFILE API SCHEMAS

from typing import Annotated

from pydantic import (
    AwareDatetime,
    Field,
    StrictBool,
    StringConstraints,
    UUID4
)

from .auth import AuthSchema


# ==========================================
# 1. REUSABLE PROFILE FIELD TYPES
# ==========================================

ProfileFullName = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=120
    )
]

ProfileEmail = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=254
    )
]

ProfilePhoneNumber = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=3,
        max_length=16,
        pattern=r"^\+[1-9][0-9]{1,14}$"
    )
]


# ==========================================
# 2. AUTHENTICATED USER PROFILE RESPONSE
# ==========================================

class UserProfileResponse(AuthSchema):

    user_id: UUID4

    full_name: ProfileFullName

    email: ProfileEmail = Field(
        repr=False
    )

    phone_number: ProfilePhoneNumber = Field(
        repr=False
    )

    email_verified: StrictBool

    phone_verified: StrictBool

    is_active: StrictBool

    created_at: AwareDatetime

    updated_at: AwareDatetime


# ==========================================
# 3. AUTOMATED PROFILE SCHEMA TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import datetime, timezone
    from uuid import uuid1, uuid4

    from pydantic import ValidationError


    class UserProfileSchemaTests(unittest.TestCase):

        def setUp(self):

            self.now = datetime.now(
                timezone.utc
            )

            self.user_id = uuid4()

            self.data = {
                "user_id": self.user_id,
                "full_name": "Synthetic Test User",
                "email": "customer@example.com",
                "phone_number": "+918123456789",
                "email_verified": True,
                "phone_verified": True,
                "is_active": True,
                "created_at": self.now,
                "updated_at": self.now
            }

        def build_profile(self, **overrides):

            arguments = {
                **self.data,
                **overrides
            }

            return UserProfileResponse(
                **arguments
            )

        # ==================================
        # VALID PROFILE RESPONSES
        # ==================================

        def test_valid_profile_response(self):

            profile = self.build_profile()

            self.assertEqual(
                profile.user_id,
                self.user_id
            )

            self.assertEqual(
                profile.full_name,
                self.data["full_name"]
            )

            self.assertEqual(
                profile.email,
                self.data["email"]
            )

            self.assertEqual(
                profile.phone_number,
                self.data["phone_number"]
            )

            self.assertTrue(
                profile.email_verified
            )

            self.assertTrue(
                profile.phone_verified
            )

            self.assertTrue(
                profile.is_active
            )

        def test_profile_json_serialization(self):

            profile = self.build_profile()

            data = profile.model_dump(
                mode="json"
            )

            self.assertEqual(
                data["user_id"],
                str(self.user_id)
            )

            self.assertEqual(
                data["email"],
                self.data["email"]
            )

            self.assertEqual(
                data["phone_number"],
                self.data["phone_number"]
            )

            self.assertIsInstance(
                data["created_at"],
                str
            )

            self.assertIsInstance(
                data["updated_at"],
                str
            )

        def test_exact_public_response_fields(self):

            profile = self.build_profile()

            self.assertEqual(
                set(profile.model_dump()),
                {
                    "user_id",
                    "full_name",
                    "email",
                    "phone_number",
                    "email_verified",
                    "phone_verified",
                    "is_active",
                    "created_at",
                    "updated_at"
                }
            )

        # ==================================
        # SENSITIVE FIELD PROTECTION
        # ==================================

        def test_password_hash_rejected(self):

            with self.assertRaises(
                ValidationError
            ):

                self.build_profile(
                    password_hash="PRIVATE_HASH"
                )

        def test_access_token_rejected(self):

            with self.assertRaises(
                ValidationError
            ):

                self.build_profile(
                    access_token="a" * 64
                )

        def test_refresh_token_rejected(self):

            with self.assertRaises(
                ValidationError
            ):

                self.build_profile(
                    refresh_token="b" * 64
                )

        def test_internal_fields_rejected(self):

            private_fields = (
                "password",
                "access_token_hash",
                "refresh_token_hash",
                "otp_code",
                "otp_digest",
                "session_id"
            )

            for field_name in private_fields:

                with self.subTest(
                    field=field_name
                ):

                    with self.assertRaises(
                        ValidationError
                    ):

                        self.build_profile(
                            **{
                                field_name:
                                    "PRIVATE_VALUE"
                            }
                        )

        def test_contact_values_hidden_in_repr(self):

            profile = self.build_profile()

            representation = repr(profile)

            self.assertNotIn(
                self.data["email"],
                representation
            )

            self.assertNotIn(
                self.data["phone_number"],
                representation
            )

        # ==================================
        # PROFILE FIELD VALIDATION
        # ==================================

        def test_invalid_user_identifiers_rejected(self):

            for value in (
                None,
                "",
                "invalid-uuid",
                uuid1()
            ):

                with self.subTest(
                    value_type=type(value).__name__
                ):

                    with self.assertRaises(
                        ValidationError
                    ):

                        self.build_profile(
                            user_id=value
                        )

        def test_invalid_full_names_rejected(self):

            invalid_names = (
                "",
                None,
                123456,
                "a" * 121
            )

            for value in invalid_names:

                with self.subTest(
                    value_type=type(value).__name__
                ):

                    with self.assertRaises(
                        ValidationError
                    ):

                        self.build_profile(
                            full_name=value
                        )

        def test_invalid_email_fields_rejected(self):

            invalid_emails = (
                "",
                None,
                123456,
                "a" * 255
            )

            for value in invalid_emails:

                with self.subTest(
                    value_type=type(value).__name__
                ):

                    with self.assertRaises(
                        ValidationError
                    ):

                        self.build_profile(
                            email=value
                        )

        def test_invalid_phone_numbers_rejected(self):

            invalid_numbers = (
                "",
                None,
                1234567890,
                "9876543210",
                "+09876543210",
                "+91 9876543210",
                "+91-9876543210",
                "+" + "1" * 16,
                "+1abcdef"
            )

            for value in invalid_numbers:

                with self.subTest(
                    value_type=type(value).__name__
                ):

                    with self.assertRaises(
                        ValidationError
                    ):

                        self.build_profile(
                            phone_number=value
                        )

        def test_verification_fields_require_boolean(self):

            boolean_fields = (
                "email_verified",
                "phone_verified",
                "is_active"
            )

            invalid_values = (
                "true",
                "false",
                1,
                0,
                None
            )

            for field_name in boolean_fields:

                for value in invalid_values:

                    with self.subTest(
                        field=field_name,
                        value=value
                    ):

                        with self.assertRaises(
                            ValidationError
                        ):

                            self.build_profile(
                                **{
                                    field_name: value
                                }
                            )

        # ==================================
        # TIMESTAMP VALIDATION
        # ==================================

        def test_created_at_requires_timezone(self):

            with self.assertRaises(
                ValidationError
            ):

                self.build_profile(
                    created_at=datetime.now()
                )

        def test_updated_at_requires_timezone(self):

            with self.assertRaises(
                ValidationError
            ):

                self.build_profile(
                    updated_at=datetime.now()
                )

        # ==================================
        # SCHEMA IMMUTABILITY
        # ==================================

        def test_profile_is_immutable(self):

            profile = self.build_profile()

            with self.assertRaises(
                ValidationError
            ):

                profile.is_active = False

        def test_required_fields_cannot_be_omitted(self):

            for field_name in self.data:

                arguments = self.data.copy()

                del arguments[field_name]

                with self.subTest(
                    field=field_name
                ):

                    with self.assertRaises(
                        ValidationError
                    ):

                        UserProfileResponse(
                            **arguments
                        )


    print("=" * 65)
    print("DOCUFLOW AI - USER PROFILE SCHEMA TESTS")
    print("=" * 65)

    unittest.main(verbosity=2)