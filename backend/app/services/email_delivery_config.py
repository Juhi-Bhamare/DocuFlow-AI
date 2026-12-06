# DOCUFLOW AI - EMAIL DELIVERY CONFIGURATION

import os

from pathlib import Path

from dotenv import dotenv_values
from pydantic import SecretStr

from .email_delivery_service import (
    EmailDeliverySettings,
    EmailDeliveryService,
    EmailDeliveryConfigurationError
)


# ==========================================
# 1. CONFIGURATION CONSTANTS
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


# ==========================================
# 2. LOAD EMAIL DELIVERY SETTINGS
# ==========================================

def load_email_delivery_settings(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> EmailDeliverySettings:

    """Load and validate SMTP configuration."""

    try:

        file_values = dotenv_values(
            env_file,
            encoding="utf-8-sig",
            interpolate=False
        )

    except (OSError, UnicodeError):

        raise EmailDeliveryConfigurationError(
            "Unable to read email delivery configuration."
        ) from None

    # System environment variables take priority.

    def get_setting(name, default=None):

        if name in os.environ:

            return os.environ[name]

        return file_values.get(name, default)

    # ======================================
    # 3. APPLICATION ENVIRONMENT
    # ======================================

    app_env = get_setting(
        "APP_ENV",
        "development"
    )

    if app_env not in (
        "development",
        "test",
        "production"
    ):

        raise EmailDeliveryConfigurationError(
            "Invalid application environment."
        )

    # ======================================
    # 4. REQUIRED SMTP SETTINGS
    # ======================================

    host = get_setting("SMTP_HOST")

    port = get_setting("SMTP_PORT")

    mode = get_setting("SMTP_MODE")

    sender_email = get_setting(
        "SMTP_SENDER_EMAIL"
    )

    timeout = get_setting(
        "SMTP_TIMEOUT_SECONDS",
        "15"
    )

    required_settings = {
        "SMTP_HOST": host,
        "SMTP_PORT": port,
        "SMTP_MODE": mode,
        "SMTP_SENDER_EMAIL": sender_email
    }

    for name, value in required_settings.items():

        if (
            not isinstance(value, str)
            or not value.strip()
        ):

            raise EmailDeliveryConfigurationError(
                f"Missing required SMTP setting: {name}"
            )

    # ======================================
    # 5. NUMERIC SETTINGS
    # ======================================

    try:

        port_number = int(port)

        timeout_seconds = int(timeout)

    except (TypeError, ValueError):

        raise EmailDeliveryConfigurationError(
            "Invalid numeric SMTP configuration."
        ) from None

    # ======================================
    # 6. PRIVATE SMTP CREDENTIALS
    # ======================================

    username = get_setting("SMTP_USERNAME")

    password = get_setting("SMTP_PASSWORD")

    # Empty values represent unconfigured
    # optional credentials.

    if username == "":

        username = None

    if password == "":

        password = None

    protected_password = (
        SecretStr(password)
        if password is not None
        else None
    )

    # ======================================
    # 7. PRODUCTION SAFETY
    # ======================================

    if (
        app_env == "production"
        and mode == "local_plaintext"
    ):

        raise EmailDeliveryConfigurationError(
            "Plaintext SMTP is disabled in production."
        )

    # ======================================
    # 8. VALIDATED IMMUTABLE SETTINGS
    # ======================================

    return EmailDeliverySettings(
        host=host,
        port=port_number,
        mode=mode,
        sender_email=sender_email,
        username=username,
        password=protected_password,
        timeout_seconds=timeout_seconds
    )


# ==========================================
# 9. EMAIL SERVICE FACTORY
# ==========================================

def build_email_delivery_service(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> EmailDeliveryService:

    settings = load_email_delivery_settings(
        env_file
    )

    return EmailDeliveryService(settings)


# ==========================================
# 10. AUTOMATED CONFIGURATION TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from tempfile import TemporaryDirectory
    from unittest.mock import patch


    class EmailDeliveryConfigTests(unittest.TestCase):

        def setUp(self):

            self.local_config = (
                "APP_ENV=development\n"
                "SMTP_HOST=127.0.0.1\n"
                "SMTP_PORT=1025\n"
                "SMTP_MODE=local_plaintext\n"
                "SMTP_SENDER_EMAIL=security@example.com\n"
                "SMTP_USERNAME=\n"
                "SMTP_PASSWORD=\n"
                "SMTP_TIMEOUT_SECONDS=15\n"
            )

            self.secure_config = (
                "APP_ENV=development\n"
                "SMTP_HOST=smtp.example.com\n"
                "SMTP_PORT=587\n"
                "SMTP_MODE=starttls\n"
                "SMTP_SENDER_EMAIL=security@example.com\n"
                "SMTP_USERNAME=synthetic-user\n"
                "SMTP_PASSWORD=synthetic-private-password\n"
                "SMTP_TIMEOUT_SECONDS=20\n"
            )

        def load_config(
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

                    return load_email_delivery_settings(
                        env_file
                    )

        def test_local_configuration(self):

            settings = self.load_config(
                self.local_config
            )

            self.assertEqual(
                settings.host,
                "127.0.0.1"
            )

            self.assertEqual(
                settings.port,
                1025
            )

            self.assertEqual(
                settings.mode,
                "local_plaintext"
            )

        def test_empty_credentials_are_optional(self):

            settings = self.load_config(
                self.local_config
            )

            self.assertIsNone(settings.username)
            self.assertIsNone(settings.password)

        def test_secure_configuration(self):

            settings = self.load_config(
                self.secure_config
            )

            self.assertEqual(settings.port, 587)

            self.assertEqual(
                settings.mode,
                "starttls"
            )

            self.assertEqual(
                settings.timeout_seconds,
                20
            )

            self.assertIsInstance(
                settings.password,
                SecretStr
            )

        def test_credentials_are_masked(self):

            settings = self.load_config(
                self.secure_config
            )

            self.assertNotIn(
                "synthetic-private-password",
                repr(settings)
            )

            self.assertNotIn(
                "synthetic-user",
                repr(settings)
            )

            self.assertNotIn(
                "synthetic-private-password",
                str(settings.password)
            )

        def test_environment_variable_priority(self):

            settings = self.load_config(
                self.local_config,
                {
                    "SMTP_PORT": "2025",
                    "SMTP_TIMEOUT_SECONDS": "25"
                }
            )

            self.assertEqual(settings.port, 2025)

            self.assertEqual(
                settings.timeout_seconds,
                25
            )

        def test_missing_configuration_rejected(self):

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ):

                self.load_config("")

        def test_invalid_numeric_values_rejected(self):

            invalid_settings = (
                {"SMTP_PORT": "invalid"},
                {"SMTP_PORT": "0"},
                {"SMTP_PORT": "65536"},
                {"SMTP_TIMEOUT_SECONDS": "invalid"},
                {"SMTP_TIMEOUT_SECONDS": "0"},
                {"SMTP_TIMEOUT_SECONDS": "61"}
            )

            for overrides in invalid_settings:

                with self.assertRaises(
                    EmailDeliveryConfigurationError
                ):

                    self.load_config(
                        self.local_config,
                        overrides
                    )

        def test_invalid_sender_rejected(self):

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ):

                self.load_config(
                    self.local_config,
                    {
                        "SMTP_SENDER_EMAIL":
                            "invalid-email"
                    }
                )

        def test_incomplete_credentials_rejected(self):

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ):

                self.load_config(
                    self.secure_config,
                    {"SMTP_PASSWORD": ""}
                )

        def test_remote_plaintext_rejected(self):

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ):

                self.load_config(
                    self.local_config,
                    {
                        "SMTP_HOST":
                            "smtp.example.com"
                    }
                )

        def test_production_plaintext_rejected(self):

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ):

                self.load_config(
                    self.local_config,
                    {"APP_ENV": "production"}
                )

        def test_production_tls_allowed(self):

            settings = self.load_config(
                self.secure_config,
                {"APP_ENV": "production"}
            )

            self.assertEqual(
                settings.mode,
                "starttls"
            )

        def test_invalid_environment_rejected(self):

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ):

                self.load_config(
                    self.local_config,
                    {"APP_ENV": "unsupported"}
                )

        def test_safe_configuration_errors(self):

            private_value = "PRIVATE_INVALID_VALUE"

            with self.assertRaises(
                EmailDeliveryConfigurationError
            ) as captured:

                self.load_config(
                    self.local_config,
                    {"SMTP_PORT": private_value}
                )

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )

        def test_service_factory(self):

            with TemporaryDirectory() as directory:

                env_file = Path(directory) / ".env"

                env_file.write_text(
                    self.local_config,
                    encoding="utf-8"
                )

                with patch.dict(
                    os.environ,
                    {},
                    clear=True
                ):

                    with patch(
                        "smtplib.SMTP"
                    ) as smtp:

                        service = (
                            build_email_delivery_service(
                                env_file
                            )
                        )

                        self.assertIsInstance(
                            service,
                            EmailDeliveryService
                        )

                        smtp.assert_not_called()


    unittest.main(verbosity=2)