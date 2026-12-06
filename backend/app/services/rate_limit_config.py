# DOCUFLOW AI - RATE LIMIT CONFIGURATION SERVICE

import hmac
import os
import re

from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr

from .database_connection import DatabaseConnection

from .rate_limit_service import (
    RateLimitService,
    RateLimitConfigurationError
)


# ==========================================
# 1. CONFIGURATION CONSTANTS
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

SECRET_PATTERN = re.compile(r"[0-9a-f]{64}")

SECRET_ENV_NAME = "RATE_LIMIT_SECRET_KEY"


# ==========================================
# 2. IMMUTABLE RATE LIMIT SETTINGS
# ==========================================

@dataclass(frozen=True)
class RateLimitSettings:

    secret_key: SecretStr = field(repr=False)

    def __post_init__(self):

        if not isinstance(self.secret_key, SecretStr):

            raise RateLimitConfigurationError(
                "Invalid rate limit security key."
            )

        value = self.secret_key.get_secret_value()

        if SECRET_PATTERN.fullmatch(value) is None:

            raise RateLimitConfigurationError(
                "Invalid rate limit security key."
            )

    # ======================================
    # 3. INITIALIZE RATE LIMIT SERVICE
    # ======================================

    def build_rate_limit_service(
        self,
        database: DatabaseConnection
    ) -> RateLimitService:

        key_bytes = bytes.fromhex(
            self.secret_key.get_secret_value()
        )

        return RateLimitService(
            database=database,
            secret_key=key_bytes
        )


# ==========================================
# 4. LOAD RATE LIMIT CONFIGURATION
# ==========================================

def load_rate_limit_settings(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> RateLimitSettings:

    """Load and validate private rate limit configuration."""

    try:

        file_values = dotenv_values(
            env_file,
            encoding="utf-8-sig",
            interpolate=False
        )

    except (OSError, UnicodeError):

        raise RateLimitConfigurationError(
            "Unable to read rate limit configuration."
        ) from None

    def get_setting(name):

        # System environment variables take priority.

        if name in os.environ:

            return os.environ[name]

        return file_values.get(name)

    secret_key = get_setting(SECRET_ENV_NAME)

    if (
        not isinstance(secret_key, str)
        or SECRET_PATTERN.fullmatch(secret_key) is None
    ):

        raise RateLimitConfigurationError(
            "Invalid or missing rate limit security key."
        )

    # Prevent reuse of existing application secrets.

    for name in (
        "OTP_SECRET_KEY",
        "DB_PASSWORD",
        "DEV_ACCESS_TOKEN"
    ):

        existing_secret = get_setting(name)

        if existing_secret and hmac.compare_digest(
            secret_key.encode("utf-8"),
            existing_secret.encode("utf-8")
        ):

            raise RateLimitConfigurationError(
                "Rate limit security key must be independent."
            )

    return RateLimitSettings(
        secret_key=SecretStr(secret_key)
    )


# ==========================================
# 5. AUTOMATED CONFIGURATION TESTS
# ==========================================

if __name__ == "__main__":

    import secrets
    import unittest

    from dataclasses import FrozenInstanceError
    from tempfile import TemporaryDirectory
    from unittest.mock import MagicMock, patch


    class RateLimitConfigurationTests(unittest.TestCase):

        def setUp(self):

            self.key = secrets.token_hex(32)

            self.settings = RateLimitSettings(
                secret_key=SecretStr(self.key)
            )

        def load_test_configuration(
            self,
            contents,
            environment=None
        ):

            with TemporaryDirectory() as directory:

                env_file = Path(directory) / ".env"

                env_file.write_text(
                    contents,
                    encoding="utf-8"
                )

                with patch.dict(
                    os.environ,
                    environment or {},
                    clear=True
                ):

                    return load_rate_limit_settings(
                        env_file
                    )

        def test_valid_security_key(self):

            self.assertEqual(
                self.settings.secret_key.get_secret_value(),
                self.key
            )

        def test_invalid_security_keys_rejected(self):

            for value in (
                "",
                "invalid",
                "a" * 63,
                "a" * 65,
                "A" * 64,
                "g" * 64
            ):

                with self.subTest(length=len(value)):

                    with self.assertRaises(
                        RateLimitConfigurationError
                    ):

                        RateLimitSettings(
                            secret_key=SecretStr(value)
                        )

        def test_unprotected_key_type_rejected(self):

            with self.assertRaises(
                RateLimitConfigurationError
            ):

                RateLimitSettings(
                    secret_key=self.key
                )

        def test_secret_masking(self):

            self.assertNotIn(
                self.key,
                repr(self.settings)
            )

            self.assertNotIn(
                self.key,
                str(self.settings.secret_key)
            )

        def test_immutable_settings(self):

            with self.assertRaises(FrozenInstanceError):

                self.settings.secret_key = SecretStr(
                    secrets.token_hex(32)
                )

        def test_environment_file_loading(self):

            settings = self.load_test_configuration(
                f"RATE_LIMIT_SECRET_KEY={self.key}\n"
            )

            self.assertEqual(
                settings.secret_key.get_secret_value(),
                self.key
            )

        def test_environment_priority(self):

            override_key = secrets.token_hex(32)

            settings = self.load_test_configuration(
                f"RATE_LIMIT_SECRET_KEY={self.key}\n",
                {
                    "RATE_LIMIT_SECRET_KEY":
                        override_key
                }
            )

            self.assertEqual(
                settings.secret_key.get_secret_value(),
                override_key
            )

        def test_missing_security_key_rejected(self):

            with self.assertRaises(
                RateLimitConfigurationError
            ):

                self.load_test_configuration("")

        def test_invalid_environment_override_rejected(self):

            with self.assertRaises(
                RateLimitConfigurationError
            ):

                self.load_test_configuration(
                    f"RATE_LIMIT_SECRET_KEY={self.key}\n",
                    {
                        "RATE_LIMIT_SECRET_KEY":
                            "invalid"
                    }
                )

        def test_credential_reuse_rejected(self):

            for name in (
                "OTP_SECRET_KEY",
                "DB_PASSWORD",
                "DEV_ACCESS_TOKEN"
            ):

                with self.subTest(credential=name):

                    with self.assertRaises(
                        RateLimitConfigurationError
                    ):

                        self.load_test_configuration(
                            f"RATE_LIMIT_SECRET_KEY={self.key}\n"
                            f"{name}={self.key}\n"
                        )

        def test_safe_configuration_errors(self):

            private_value = "PRIVATE_INVALID_SECRET"

            with self.assertRaises(
                RateLimitConfigurationError
            ) as captured:

                self.load_test_configuration(
                    f"RATE_LIMIT_SECRET_KEY={private_value}\n"
                )

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )

        def test_service_initialization(self):

            database = MagicMock()

            service = (
                self.settings.build_rate_limit_service(
                    database
                )
            )

            self.assertIsInstance(
                service,
                RateLimitService
            )

            expected_service = RateLimitService(
                database=database,
                secret_key=bytes.fromhex(self.key)
            )

            first_hash = service.hash_subject(
                "login_email",
                "customer@example.com"
            )

            second_hash = expected_service.hash_subject(
                "login_email",
                "customer@example.com"
            )

            self.assertEqual(
                first_hash,
                second_hash
            )

            database.engine.begin.assert_not_called()


    unittest.main(verbosity=2)