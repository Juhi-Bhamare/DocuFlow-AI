# DOCUFLOW AI - AUTHENTICATION API SCHEMAS

import re

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    BeforeValidator,
    AwareDatetime,
    UUID4
)


# ==========================================
# 1. INPUT VALIDATION HELPERS
# ==========================================

def validate_password_input(value):

    if (
        type(value) is not str
        or not 1 <= len(value) <= 128
    ):

        raise ValueError(
            "Invalid password input."
        )

    return value


def validate_otp_input(value):

    if (
        type(value) is not str
        or re.fullmatch(r"[0-9]{6}", value) is None
    ):

        raise ValueError(
            "Invalid verification code format."
        )

    return value


def validate_token_input(value):

    if (
        type(value) is not str
        or re.fullmatch(r"[0-9a-f]{64}", value) is None
    ):

        raise ValueError(
            "Invalid authentication credential format."
        )

    return value


# ==========================================
# 2. REUSABLE FIELD TYPES
# ==========================================

EmailInput = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=1024
    )
]

PhoneInput = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=64
    )
]

FullNameInput = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=512
    )
]

PasswordInput = Annotated[
    SecretStr,
    BeforeValidator(validate_password_input)
]

OTPInput = Annotated[
    SecretStr,
    BeforeValidator(validate_otp_input)
]

TokenInput = Annotated[
    SecretStr,
    BeforeValidator(validate_token_input)
]

PublicToken = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$"
    )
]

VerificationChannel = Literal["email", "sms"]

RemainingAttempts = Annotated[
    int,
    Field(strict=True, ge=0, le=5)
]


# ==========================================
# 3. BASE AUTHENTICATION SCHEMA
# ==========================================

class AuthSchema(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
        str_strip_whitespace=False
    )


# ==========================================
# 4. REGISTRATION REQUEST SCHEMAS
# ==========================================

class RegistrationStartRequest(AuthSchema):

    full_name: FullNameInput
    email: EmailInput
    phone_number: PhoneInput


class RegistrationOTPRequest(AuthSchema):

    channel: VerificationChannel


class RegistrationOTPVerifyRequest(AuthSchema):

    challenge_id: UUID4
    channel: VerificationChannel

    code: OTPInput = Field(repr=False)


class RegistrationCompleteRequest(AuthSchema):

    password: PasswordInput = Field(repr=False)


# ==========================================
# 5. REGISTRATION RESPONSE SCHEMAS
# ==========================================

class RegistrationStartResponse(AuthSchema):

    registration_token: PublicToken = Field(
        repr=False
    )

    expires_at: AwareDatetime


class RegistrationOTPResponse(AuthSchema):

    challenge_id: UUID4

    channel: VerificationChannel

    expires_at: AwareDatetime


class RegistrationOTPVerifyResponse(AuthSchema):

    verified: StrictBool

    remaining_attempts: RemainingAttempts


class AccountCreationResponse(AuthSchema):

    user_id: UUID4

    created_at: AwareDatetime

    is_active: StrictBool


# ==========================================
# 6. LOGIN SCHEMAS
# ==========================================

class LoginRequest(AuthSchema):

    email: EmailInput

    password: PasswordInput = Field(repr=False)

    remember_me: StrictBool = False


class AuthSessionResponse(AuthSchema):

    user_id: UUID4
    session_id: UUID4

    access_token: PublicToken = Field(repr=False)

    token_type: Literal["bearer"] = "bearer"

    access_expires_at: AwareDatetime
    session_expires_at: AwareDatetime

    remember_me: StrictBool

    # Refresh tokens must never be included
    # in this JSON response.
    #
    # They will be handled through HttpOnly
    # cookies in the authentication routes.


# ==========================================
# 7. PASSWORD RECOVERY REQUEST SCHEMAS
# ==========================================

class PasswordRecoveryRequest(AuthSchema):

    email: EmailInput


class PasswordRecoveryVerifyRequest(AuthSchema):

    email: EmailInput

    code: OTPInput = Field(repr=False)


class PasswordRecoveryVerifyResponse(AuthSchema):

    reset_token: PublicToken = Field(repr=False)

    expires_at: AwareDatetime


# ==========================================
# 8. PASSWORD RESET AND CHANGE SCHEMAS
# ==========================================

class PasswordResetRequest(AuthSchema):

    reset_token: TokenInput = Field(repr=False)

    new_password: PasswordInput = Field(
        repr=False
    )


class PasswordChangeRequest(AuthSchema):

    current_password: PasswordInput = Field(
        repr=False
    )

    new_password: PasswordInput = Field(
        repr=False
    )


# ==========================================
# 9. GENERIC RESPONSE SCHEMA
# ==========================================

class AuthMessageResponse(AuthSchema):

    message: Annotated[
        str,
        StringConstraints(
            strict=True,
            min_length=1,
            max_length=512
        )
    ]


# ==========================================
# 10. AUTOMATED SCHEMA TESTS
# ==========================================

if __name__ == "__main__":

    import secrets
    import unittest

    from datetime import datetime, timedelta, timezone
    from uuid import uuid4

    from pydantic import ValidationError


    class AuthenticationSchemaTests(unittest.TestCase):

        def setUp(self):

            self.now = datetime.now(timezone.utc)

            self.password = (
                "Synthetic-Secure-Password-2026!"
            )

            self.token = secrets.token_hex(32)

        def session_data(self):

            return {
                "user_id": uuid4(),
                "session_id": uuid4(),
                "access_token": self.token,
                "access_expires_at": (
                    self.now + timedelta(minutes=15)
                ),
                "session_expires_at": (
                    self.now + timedelta(hours=24)
                ),
                "remember_me": False
            }

        # ==================================
        # REGISTRATION VALIDATION
        # ==================================

        def test_valid_registration_request(self):

            request = RegistrationStartRequest(
                full_name="Synthetic Test User",
                email="customer@example.com",
                phone_number="+918123456789"
            )

            self.assertEqual(
                request.full_name,
                "Synthetic Test User"
            )

        def test_unexpected_request_fields_rejected(self):

            with self.assertRaises(ValidationError):

                RegistrationStartRequest(
                    full_name="Synthetic Test User",
                    email="customer@example.com",
                    phone_number="+918123456789",
                    is_active=True
                )

        def test_oversized_contact_fields_rejected(self):

            invalid_fields = (
                {"email": "a" * 1025},
                {"phone_number": "1" * 65},
                {"full_name": "a" * 513}
            )

            for overrides in invalid_fields:

                arguments = {
                    "full_name": "Synthetic Test User",
                    "email": "customer@example.com",
                    "phone_number": "+918123456789"
                }

                arguments.update(overrides)

                with self.assertRaises(ValidationError):

                    RegistrationStartRequest(
                        **arguments
                    )

        # ==================================
        # OTP VALIDATION
        # ==================================

        def test_otp_leading_zero_preserved(self):

            request = RegistrationOTPVerifyRequest(
                challenge_id=uuid4(),
                channel="email",
                code="012345"
            )

            self.assertEqual(
                request.code.get_secret_value(),
                "012345"
            )

        def test_invalid_otp_formats_rejected(self):

            invalid_codes = (
                "",
                "12345",
                "1234567",
                "abcdef",
                "１２３４５６",
                "12345 ",
                123456,
                None
            )

            for code in invalid_codes:

                with self.subTest(
                    value_type=type(code).__name__
                ):

                    with self.assertRaises(ValidationError):

                        PasswordRecoveryVerifyRequest(
                            email="customer@example.com",
                            code=code
                        )

        def test_invalid_verification_channel_rejected(self):

            with self.assertRaises(ValidationError):

                RegistrationOTPRequest(
                    channel="whatsapp"
                )

        def test_invalid_challenge_identifier_rejected(self):

            with self.assertRaises(ValidationError):

                RegistrationOTPVerifyRequest(
                    challenge_id="invalid",
                    channel="email",
                    code="012345"
                )

        # ==================================
        # LOGIN VALIDATION
        # ==================================

        def test_remember_me_default(self):

            request = LoginRequest(
                email="customer@example.com",
                password=self.password
            )

            self.assertFalse(request.remember_me)

        def test_remember_me_requires_boolean(self):

            for invalid in ("true", "false", 1, 0, None):

                with self.assertRaises(ValidationError):

                    LoginRequest(
                        email="customer@example.com",
                        password=self.password,
                        remember_me=invalid
                    )

        # ==================================
        # PASSWORD INPUT PROTECTION
        # ==================================

        def test_password_whitespace_preserved(self):

            password = "  Synthetic Password!  "

            request = RegistrationCompleteRequest(
                password=password
            )

            self.assertEqual(
                request.password.get_secret_value(),
                password
            )

        def test_invalid_password_input_rejected(self):

            for password in ("", "a" * 129, 123456, None):

                with self.assertRaises(ValidationError):

                    RegistrationCompleteRequest(
                        password=password
                    )

        def test_sensitive_request_values_hidden(self):

            request = LoginRequest(
                email="customer@example.com",
                password=self.password
            )

            self.assertNotIn(
                self.password,
                repr(request)
            )

            self.assertNotIn(
                self.password,
                request.model_dump_json()
            )

            recovery = PasswordRecoveryVerifyRequest(
                email="customer@example.com",
                code="012345"
            )

            self.assertNotIn(
                "012345",
                repr(recovery)
            )

            self.assertNotIn(
                "012345",
                recovery.model_dump_json()
            )

        # ==================================
        # PASSWORD RESET CREDENTIALS
        # ==================================

        def test_invalid_reset_token_rejected(self):

            invalid_tokens = (
                "",
                "invalid-token",
                "a" * 63,
                "a" * 65,
                "A" * 64,
                "g" * 64,
                None
            )

            for token in invalid_tokens:

                with self.assertRaises(ValidationError):

                    PasswordResetRequest(
                        reset_token=token,
                        new_password=self.password
                    )

        # ==================================
        # RESPONSE SECURITY
        # ==================================

        def test_access_token_response(self):

            response = AuthSessionResponse(
                **self.session_data()
            )

            data = response.model_dump(
                mode="json"
            )

            self.assertEqual(
                data["access_token"],
                self.token
            )

            self.assertEqual(
                data["token_type"],
                "bearer"
            )

            self.assertNotIn(
                "refresh_token",
                data
            )

            self.assertNotIn(
                "password_hash",
                data
            )

            self.assertNotIn(
                self.token,
                repr(response)
            )

        def test_registration_token_response(self):

            response = RegistrationStartResponse(
                registration_token=self.token,
                expires_at=(
                    self.now + timedelta(minutes=30)
                )
            )

            self.assertEqual(
                response.model_dump()["registration_token"],
                self.token
            )

            self.assertNotIn(
                self.token,
                repr(response)
            )

        def test_reset_token_response(self):

            response = PasswordRecoveryVerifyResponse(
                reset_token=self.token,
                expires_at=(
                    self.now + timedelta(minutes=10)
                )
            )

            self.assertEqual(
                response.model_dump()["reset_token"],
                self.token
            )

            self.assertNotIn(
                self.token,
                repr(response)
            )

        def test_timezone_aware_expiration_required(self):

            with self.assertRaises(ValidationError):

                RegistrationStartResponse(
                    registration_token=self.token,
                    expires_at=datetime.now()
                )

        def test_unexpected_response_fields_rejected(self):

            arguments = self.session_data()

            arguments["refresh_token"] = (
                secrets.token_hex(32)
            )

            with self.assertRaises(ValidationError):

                AuthSessionResponse(
                    **arguments
                )


    unittest.main(verbosity=2)