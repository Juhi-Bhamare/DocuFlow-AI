# DOCUFLOW AI - SMS DELIVERY CONFIGURATION

import os

from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from .sms_delivery_service import (
    SMSDeliveryService,
    LocalSMSDeliveryService,
    SMSDeliveryConfigurationError
)


# ==========================================
# 1. CONFIGURATION CONSTANTS
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

SUPPORTED_ENVIRONMENTS = (
    "development",
    "test",
    "production"
)

SUPPORTED_SMS_MODES = (
    "local_simulated",
)


# ==========================================
# 2. IMMUTABLE SMS SETTINGS
# ==========================================

@dataclass(frozen=True)
class SMSDeliverySettings:

    app_env: str
    mode: str

    def __post_init__(self):

        if self.app_env not in SUPPORTED_ENVIRONMENTS:

            raise SMSDeliveryConfigurationError(
                "Invalid application environment."
            )

        if self.mode not in SUPPORTED_SMS_MODES:

            raise SMSDeliveryConfigurationError(
                "Unsupported SMS delivery mode."
            )

        # Simulated SMS delivery must never be
        # available in production.

        if (
            self.mode == "local_simulated"
            and self.app_env not in (
                "development",
                "test"
            )
        ):

            raise SMSDeliveryConfigurationError(
                "Simulated SMS delivery is restricted "
                "to development and testing."
            )


# ==========================================
# 3. LOAD SMS CONFIGURATION
# ==========================================

def load_sms_delivery_settings(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> SMSDeliverySettings:

    """Load and validate SMS delivery settings."""

    try:

        file_values = dotenv_values(
            env_file,
            encoding="utf-8-sig",
            interpolate=False
        )

    except (OSError, UnicodeError):

        raise SMSDeliveryConfigurationError(
            "Unable to read SMS configuration."
        ) from None

    def get_setting(name):

        # System environment variables take priority.

        if name in os.environ:

            return os.environ[name]

        return file_values.get(name)

    app_env = get_setting("APP_ENV")

    mode = get_setting("SMS_MODE")

    if not isinstance(app_env, str) or not app_env:

        raise SMSDeliveryConfigurationError(
            "Missing application environment."
        )

    if not isinstance(mode, str) or not mode:

        raise SMSDeliveryConfigurationError(
            "Missing SMS delivery mode."
        )

    return SMSDeliverySettings(
        app_env=app_env,
        mode=mode
    )


# ==========================================
# 4. SMS DELIVERY SERVICE FACTORY
# ==========================================

def build_sms_delivery_service(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> SMSDeliveryService:

    settings = load_sms_delivery_settings(
        env_file
    )

    if settings.mode == "local_simulated":

        return LocalSMSDeliveryService(
            app_env=settings.app_env
        )

    # Future production providers will be
    # initialized here.

    raise SMSDeliveryConfigurationError(
        "SMS delivery provider is unavailable."
    )


# ==========================================
# 5. AUTOMATED CONFIGURATION TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from dataclasses import FrozenInstanceError
    from tempfile import TemporaryDirectory
    from unittest.mock import patch


    class SMSDeliveryConfigTests(unittest.TestCase):

        def setUp(self):

            self.local_config = (
                "APP_ENV=development\n"
                "SMS_MODE=local_simulated\n"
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

                    return load_sms_delivery_settings(
                        env_file
                    )

        def test_development_configuration(self):

            settings = self.load_config(
                self.local_config
            )

            self.assertEqual(
                settings.app_env,
                "development"
            )

            self.assertEqual(
                settings.mode,
                "local_simulated"
            )

        def test_test_environment_allowed(self):

            settings = self.load_config(
                self.local_config,
                {"APP_ENV": "test"}
            )

            self.assertEqual(
                settings.app_env,
                "test"
            )

        def test_production_simulation_rejected(self):

            with self.assertRaises(
                SMSDeliveryConfigurationError
            ):

                self.load_config(
                    self.local_config,
                    {"APP_ENV": "production"}
                )

        def test_invalid_environment_rejected(self):

            for environment in (
                "",
                "staging",
                "unsupported"
            ):

                with self.assertRaises(
                    SMSDeliveryConfigurationError
                ):

                    self.load_config(
                        self.local_config,
                        {"APP_ENV": environment}
                    )

        def test_missing_environment_rejected(self):

            with self.assertRaises(
                SMSDeliveryConfigurationError
            ):

                self.load_config(
                    "SMS_MODE=local_simulated\n"
                )

        def test_missing_sms_mode_rejected(self):

            with self.assertRaises(
                SMSDeliveryConfigurationError
            ):

                self.load_config(
                    "APP_ENV=development\n"
                )

        def test_unsupported_provider_rejected(self):

            for mode in (
                "",
                "twilio",
                "unsupported"
            ):

                with self.assertRaises(
                    SMSDeliveryConfigurationError
                ):

                    self.load_config(
                        self.local_config,
                        {"SMS_MODE": mode}
                    )

        def test_settings_are_immutable(self):

            settings = self.load_config(
                self.local_config
            )

            with self.assertRaises(
                FrozenInstanceError
            ):

                settings.mode = "unsupported"

        def test_safe_configuration_errors(self):

            private_value = "PRIVATE_INVALID_PROVIDER"

            with self.assertRaises(
                SMSDeliveryConfigurationError
            ) as captured:

                self.load_config(
                    self.local_config,
                    {"SMS_MODE": private_value}
                )

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )

        def test_service_factory_and_delivery(self):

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

                    service = build_sms_delivery_service(
                        env_file
                    )

                    self.assertIsInstance(
                        service,
                        LocalSMSDeliveryService
                    )

                    service.send_otp(
                        recipient="+918123456789",
                        code="012345",
                        purpose="registration"
                    )

                    self.assertEqual(
                        service.message_count(),
                        1
                    )

                    messages = service.drain_messages()

                    self.assertEqual(
                        len(messages),
                        1
                    )

                    self.assertIn(
                        "012345",
                        messages[0].body
                    )

                    self.assertEqual(
                        service.message_count(),
                        0
                    )


    unittest.main(verbosity=2)