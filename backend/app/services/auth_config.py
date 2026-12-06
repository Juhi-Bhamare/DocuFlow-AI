# DOCUFLOW AI - AUTHENTICATION CONFIGURATION

import os
import re
import secrets

from pathlib import Path

from dotenv import dotenv_values

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator
)

from .otp_service import (
    OTPService,
    OTP_VALIDITY_SECONDS,
    OTP_MAX_ATTEMPTS,
    OTP_RESEND_COOLDOWN_SECONDS
)


# ==========================================
# 1. CONFIGURATION CONSTANTS
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

SECRET_KEY_PATTERN = re.compile(
    r"[0-9a-f]{64}"
)


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class AuthConfigurationError(ValueError):
    """Raised when authentication settings are invalid."""


# ==========================================
# 3. AUTHENTICATION SETTINGS
# ==========================================

class AuthSettings(BaseModel):

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        hide_input_in_errors=True
    )

    # Dedicated OTP protection key.

    otp_secret_key: SecretStr

    # OTP lifecycle policies.

    otp_validity_seconds: int = Field(
        default=OTP_VALIDITY_SECONDS,
        ge=60,
        le=600
    )

    otp_max_attempts: int = Field(
        default=OTP_MAX_ATTEMPTS,
        ge=1,
        le=5
    )

    otp_resend_cooldown_seconds: int = Field(
        default=OTP_RESEND_COOLDOWN_SECONDS,
        ge=30,
        le=300
    )

    # Registration and password recovery.

    registration_lifetime_seconds: int = Field(
        default=1800,
        ge=600,
        le=3600
    )

    password_reset_lifetime_seconds: int = Field(
        default=600,
        ge=300,
        le=900
    )

    # Authentication session policies.

    access_token_lifetime_seconds: int = Field(
        default=900,
        ge=60,
        le=900
    )

    standard_session_lifetime_seconds: int = Field(
        default=86400,
        ge=900,
        le=86400
    )

    remember_me_session_lifetime_seconds: int = Field(
        default=604800,
        ge=900,
        le=604800
    )

    # Bound expensive password hashing operations
    # within each application process.

    password_hash_concurrency: int = Field(
        default=4,
        ge=1,
        le=8
    )

    # ======================================
    # 4. SECRET KEY VALIDATION
    # ======================================

    @field_validator("otp_secret_key")
    @classmethod
    def validate_otp_secret(
        cls,
        value: SecretStr
    ) -> SecretStr:

        secret = value.get_secret_value()

        if SECRET_KEY_PATTERN.fullmatch(secret) is None:

            raise ValueError(
                "OTP security key must contain "
                "64 lowercase hexadecimal characters."
            )

        return value

    # ======================================
    # 5. POLICY CONSISTENCY VALIDATION
    # ======================================

    @model_validator(mode="after")
    def validate_policy_relationships(self):

        if (
            self.otp_resend_cooldown_seconds
            >= self.otp_validity_seconds
        ):

            raise ValueError(
                "OTP resend cooldown must be shorter "
                "than OTP validity."
            )

        if (
            self.registration_lifetime_seconds
            <= self.otp_validity_seconds
        ):

            raise ValueError(
                "Registration lifetime must exceed "
                "OTP validity."
            )

        if (
            self.standard_session_lifetime_seconds
            <= self.access_token_lifetime_seconds
        ):

            raise ValueError(
                "Session lifetime must exceed "
                "access token lifetime."
            )

        if (
            self.remember_me_session_lifetime_seconds
            < self.standard_session_lifetime_seconds
        ):

            raise ValueError(
                "Remember-me session lifetime must not "
                "be shorter than standard session lifetime."
            )

        return self

    # ======================================
    # 6. SECURE SERVICE INITIALIZATION
    # ======================================

    def build_otp_service(self) -> OTPService:

        key_bytes = bytes.fromhex(
            self.otp_secret_key.get_secret_value()
        )

        return OTPService(key_bytes)


# ==========================================
# 7. ENVIRONMENT VARIABLE MAPPING
# ==========================================

ENVIRONMENT_FIELDS = {
    "OTP_SECRET_KEY":
        "otp_secret_key",

    "OTP_VALIDITY_SECONDS":
        "otp_validity_seconds",

    "OTP_MAX_ATTEMPTS":
        "otp_max_attempts",

    "OTP_RESEND_COOLDOWN_SECONDS":
        "otp_resend_cooldown_seconds",

    "AUTH_REGISTRATION_LIFETIME_SECONDS":
        "registration_lifetime_seconds",

    "AUTH_PASSWORD_RESET_LIFETIME_SECONDS":
        "password_reset_lifetime_seconds",

    "AUTH_ACCESS_TOKEN_LIFETIME_SECONDS":
        "access_token_lifetime_seconds",

    "AUTH_STANDARD_SESSION_LIFETIME_SECONDS":
        "standard_session_lifetime_seconds",

    "AUTH_REMEMBER_ME_SESSION_LIFETIME_SECONDS":
        "remember_me_session_lifetime_seconds",

    "AUTH_PASSWORD_HASH_CONCURRENCY":
        "password_hash_concurrency"
}


# ==========================================
# 8. LOAD AUTHENTICATION CONFIGURATION
# ==========================================

def load_auth_settings(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> AuthSettings:

    """Load and validate private authentication settings."""

    try:

        file_values = dotenv_values(
            env_file,
            encoding="utf-8-sig",
            interpolate=False
        )

    except (OSError, UnicodeError):

        raise AuthConfigurationError(
            "Unable to read authentication configuration."
        ) from None

    configuration = {}

    for environment_name, field_name in (
        ENVIRONMENT_FIELDS.items()
    ):

        # System environment variables take priority.

        if environment_name in os.environ:

            configuration[field_name] = (
                os.environ[environment_name]
            )

        elif environment_name in file_values:

            configuration[field_name] = (
                file_values[environment_name]
            )

    try:

        return AuthSettings(**configuration)

    except ValidationError:

        # Do not expose raw configuration values
        # through exception messages.

        raise AuthConfigurationError(
            "Invalid or missing authentication settings."
        ) from None


# ==========================================
# 9. AUTOMATED CONFIGURATION TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from tempfile import TemporaryDirectory
    from unittest.mock import patch
    from uuid import uuid4


    class AuthConfigurationTests(unittest.TestCase):

        def setUp(self):

            self.key = secrets.token_hex(32)

            self.settings = AuthSettings(
                otp_secret_key=self.key
            )

        def test_default_otp_policy(self):

            self.assertEqual(
                self.settings.otp_validity_seconds,
                300
            )

            self.assertEqual(
                self.settings.otp_max_attempts,
                5
            )

            self.assertEqual(
                self.settings.otp_resend_cooldown_seconds,
                60
            )

        def test_default_session_policy(self):

            self.assertEqual(
                self.settings.access_token_lifetime_seconds,
                900
            )

            self.assertEqual(
                self.settings.standard_session_lifetime_seconds,
                86400
            )

            self.assertEqual(
                self.settings.remember_me_session_lifetime_seconds,
                604800
            )

        def test_registration_and_reset_policy(self):

            self.assertEqual(
                self.settings.registration_lifetime_seconds,
                1800
            )

            self.assertEqual(
                self.settings.password_reset_lifetime_seconds,
                600
            )

        def test_password_hash_concurrency_policy(self):

            self.assertEqual(
                self.settings.password_hash_concurrency,
                4
            )

        def test_secret_masking(self):

            self.assertNotIn(
                self.key,
                repr(self.settings)
            )

            self.assertNotIn(
                self.key,
                self.settings.model_dump_json()
            )

        def test_missing_secret_rejected(self):

            with self.assertRaises(ValidationError):

                AuthSettings()

        def test_invalid_secret_rejected(self):

            for key in (
                "",
                "invalid",
                "a" * 63,
                "a" * 65,
                "g" * 64
            ):

                with self.assertRaises(ValidationError):

                    AuthSettings(otp_secret_key=key)

        def test_invalid_otp_attempt_limit(self):

            with self.assertRaises(ValidationError):

                AuthSettings(
                    otp_secret_key=self.key,
                    otp_max_attempts=6
                )

        def test_invalid_access_token_lifetime(self):

            with self.assertRaises(ValidationError):

                AuthSettings(
                    otp_secret_key=self.key,
                    access_token_lifetime_seconds=3600
                )

        def test_invalid_cooldown_relationship(self):

            with self.assertRaises(ValidationError):

                AuthSettings(
                    otp_secret_key=self.key,
                    otp_validity_seconds=60,
                    otp_resend_cooldown_seconds=120
                )

        def test_invalid_session_relationship(self):

            with self.assertRaises(ValidationError):

                AuthSettings(
                    otp_secret_key=self.key,
                    access_token_lifetime_seconds=900,
                    standard_session_lifetime_seconds=900
                )

        def test_invalid_remember_me_relationship(self):

            with self.assertRaises(ValidationError):

                AuthSettings(
                    otp_secret_key=self.key,
                    remember_me_session_lifetime_seconds=3600
                )

        def test_immutable_settings(self):

            with self.assertRaises(ValidationError):

                self.settings.otp_max_attempts = 100

        def test_unknown_setting_rejected(self):

            with self.assertRaises(ValidationError):

                AuthSettings(
                    otp_secret_key=self.key,
                    unexpected_setting=True
                )

        def test_otp_service_integration(self):

            service = self.settings.build_otp_service()

            context = {
                "challenge_id": uuid4(),
                "destination": "customer@example.com",
                "purpose": "registration",
                "channel": "email"
            }

            code = service.generate_code()

            digest = service.hash_code(
                code=code,
                **context
            )

            self.assertTrue(
                service.verify_code(
                    code=code,
                    stored_digest=digest,
                    **context
                )
            )

        def test_environment_file_loading(self):

            with TemporaryDirectory() as directory:

                env_file = Path(directory) / ".env"

                env_file.write_text(
                    f"OTP_SECRET_KEY={self.key}\n"
                    "OTP_MAX_ATTEMPTS=3\n",
                    encoding="utf-8"
                )

                with patch.dict(
                    os.environ,
                    {},
                    clear=True
                ):

                    settings = load_auth_settings(env_file)

                self.assertEqual(
                    settings.otp_max_attempts,
                    3
                )

                self.assertEqual(
                    settings.otp_secret_key.get_secret_value(),
                    self.key
                )

        def test_environment_priority(self):

            override_key = secrets.token_hex(32)

            with TemporaryDirectory() as directory:

                env_file = Path(directory) / ".env"

                env_file.write_text(
                    f"OTP_SECRET_KEY={self.key}\n",
                    encoding="utf-8"
                )

                with patch.dict(
                    os.environ,
                    {"OTP_SECRET_KEY": override_key},
                    clear=True
                ):

                    settings = load_auth_settings(env_file)

                self.assertEqual(
                    settings.otp_secret_key.get_secret_value(),
                    override_key
                )

        def test_safe_configuration_errors(self):

            private_value = "PRIVATE_INVALID_SECRET"

            with TemporaryDirectory() as directory:

                env_file = Path(directory) / ".env"

                env_file.write_text(
                    f"OTP_SECRET_KEY={private_value}\n",
                    encoding="utf-8"
                )

                with patch.dict(
                    os.environ,
                    {},
                    clear=True
                ):

                    with self.assertRaises(
                        AuthConfigurationError
                    ) as captured:

                        load_auth_settings(env_file)

                self.assertNotIn(
                    private_value,
                    str(captured.exception)
                )

        def test_missing_configuration_rejected(self):

            with TemporaryDirectory() as directory:

                env_file = Path(directory) / "missing.env"

                with patch.dict(
                    os.environ,
                    {},
                    clear=True
                ):

                    with self.assertRaises(
                        AuthConfigurationError
                    ):

                        load_auth_settings(env_file)


    unittest.main(verbosity=2)