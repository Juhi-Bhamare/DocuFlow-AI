# DOCUFLOW AI - API CONFIGURATION

import os
import re

from pathlib import Path
from typing import Literal
from uuid import UUID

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


PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


# ==========================================
# 1. CONFIGURATION ERROR
# ==========================================

class APIConfigurationError(ValueError):
    """Raised when API configuration is invalid."""


# ==========================================
# 2. API SETTINGS
# ==========================================

class APISettings(BaseModel):

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        str_strip_whitespace=True,
        hide_input_in_errors=True
    )

    app_name: str = Field(
        default="DocuFlow AI",
        min_length=1,
        max_length=100
    )

    app_version: Literal["0.1.0"] = "0.1.0"

    app_env: Literal[
        "development",
        "test"
    ] = "development"

    app_debug: bool = False

    api_prefix: Literal["/api/v1"] = "/api/v1"

    # Temporary account configuration.
    # Disabled by default.

    dev_account_id: UUID | None = None

    dev_access_token: SecretStr | None = Field(
        default=None,
        repr=False
    )

    @field_validator("app_debug")
    @classmethod
    def validate_debug_mode(cls, value):

        if value:

            raise ValueError(
                "Debug mode must remain disabled."
            )

        return value

    @field_validator("dev_account_id")
    @classmethod
    def validate_account_id(cls, value):

        # Reject the all-zero UUID.

        if value is not None and value.int == 0:

            raise ValueError(
                "Invalid development account ID."
            )

        return value

    @field_validator("dev_access_token")
    @classmethod
    def validate_access_token(cls, value):

        if value is None:

            return value

        token = value.get_secret_value()

        # Require a 64-character lowercase hexadecimal
        # token, generated using Python's secrets module.

        if re.fullmatch(r"[0-9a-f]{64}", token) is None:

            raise ValueError(
                "Invalid development access token."
            )

        return value

    @model_validator(mode="after")
    def validate_development_configuration(self):

        account_configured = (
            self.dev_account_id is not None
        )

        token_configured = (
            self.dev_access_token is not None
        )

        # Both settings must be provided together.

        if account_configured != token_configured:

            raise ValueError(
                "Development account and access token "
                "must be configured together."
            )

        return self

    @property
    def development_access_enabled(self) -> bool:

        return (
            self.app_env in ("development", "test")
            and self.dev_account_id is not None
            and self.dev_access_token is not None
        )


# ==========================================
# 3. LOAD API SETTINGS
# ==========================================

def load_api_settings(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> APISettings:

    try:

        file_values = dotenv_values(
            Path(env_file),
            encoding="utf-8-sig",
            interpolate=False
        )

    except (OSError, UnicodeError):

        raise APIConfigurationError(
            "Unable to read API configuration."
        ) from None

    # Only load settings relevant to the API.

    environment_keys = {
        "APP_NAME": "app_name",
        "APP_ENV": "app_env",
        "APP_DEBUG": "app_debug",
        "DEV_ACCOUNT_ID": "dev_account_id",
        "DEV_ACCESS_TOKEN": "dev_access_token"
    }

    values = {}

    for env_key, field_name in environment_keys.items():

        # System environment variables take priority.

        if env_key in os.environ:

            values[field_name] = os.environ[env_key]

        elif file_values.get(env_key) is not None:

            values[field_name] = file_values[env_key]

    try:

        return APISettings.model_validate(values)

    except ValidationError as exc:

        # Model-level validation errors may not have
        # a specific field location.

        invalid_fields = sorted({
            str(error["loc"][0])
            if error["loc"]
            else "configuration"
            for error in exc.errors()
        })

        # Never expose original configuration values.

        raise APIConfigurationError(
            "Invalid API configuration fields: "
            + ", ".join(invalid_fields)
        ) from None


# ==========================================
# 4. AUTOMATED CONFIGURATION TESTS
# ==========================================

if __name__ == "__main__":

    import secrets
    import tempfile
    import unittest

    from unittest.mock import patch
    from uuid import uuid4

    class APIConfigurationTests(unittest.TestCase):

        def setUp(self):

            self.directory = tempfile.TemporaryDirectory()

            self.addCleanup(self.directory.cleanup)

            self.env_file = (
                Path(self.directory.name) / ".env"
            )

            self.account_id = uuid4()

            self.token = secrets.token_hex(32)

            environment = patch.dict(
                os.environ,
                {},
                clear=True
            )

            environment.start()

            self.addCleanup(environment.stop)

        def write_env(self, content):

            self.env_file.write_text(
                content,
                encoding="utf-8"
            )

        def test_default_settings(self):

            settings = load_api_settings(self.env_file)

            self.assertEqual(
                settings.app_name,
                "DocuFlow AI"
            )

            self.assertEqual(
                settings.app_version,
                "0.1.0"
            )

            self.assertEqual(
                settings.app_env,
                "development"
            )

            self.assertFalse(settings.app_debug)

            self.assertEqual(
                settings.api_prefix,
                "/api/v1"
            )

        def test_environment_file_loading(self):

            self.write_env(
                'APP_NAME="DocuFlow Test"\n'
                'APP_ENV=test\n'
                'APP_DEBUG=false\n'
            )

            settings = load_api_settings(self.env_file)

            self.assertEqual(
                settings.app_name,
                "DocuFlow Test"
            )

            self.assertEqual(settings.app_env, "test")

            self.assertFalse(settings.app_debug)

        def test_system_environment_priority(self):

            self.write_env("APP_ENV=development\n")

            os.environ["APP_ENV"] = "test"

            settings = load_api_settings(self.env_file)

            self.assertEqual(settings.app_env, "test")

        def test_invalid_environment_rejected(self):

            self.write_env("APP_ENV=invalid\n")

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_production_environment_rejected(self):

            self.write_env("APP_ENV=production\n")

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_debug_mode_rejected(self):

            self.write_env("APP_DEBUG=true\n")

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_invalid_boolean_rejected(self):

            self.write_env("APP_DEBUG=invalid\n")

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_database_credentials_not_exposed(self):

            self.write_env(
                "DB_PASSWORD=SYNTHETIC_TEST_SECRET\n"
                "APP_ENV=development\n"
            )

            settings = load_api_settings(self.env_file)

            self.assertNotIn(
                "SYNTHETIC_TEST_SECRET",
                settings.model_dump_json()
            )

            self.assertNotIn(
                "db_password",
                settings.model_dump()
            )

        def test_settings_are_immutable(self):

            settings = APISettings()

            with self.assertRaises(ValidationError):

                settings.app_name = "Modified"

        def test_blank_application_name_rejected(self):

            self.write_env('APP_NAME="   "\n')

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_development_access_disabled_by_default(self):

            settings = load_api_settings(self.env_file)

            self.assertIsNone(settings.dev_account_id)

            self.assertIsNone(settings.dev_access_token)

            self.assertFalse(
                settings.development_access_enabled
            )

        def test_development_configuration_loading(self):

            self.write_env(
                f"DEV_ACCOUNT_ID={self.account_id}\n"
                f"DEV_ACCESS_TOKEN={self.token}\n"
            )

            settings = load_api_settings(self.env_file)

            self.assertEqual(
                settings.dev_account_id,
                self.account_id
            )

            self.assertEqual(
                settings.dev_access_token.get_secret_value(),
                self.token
            )

            self.assertTrue(
                settings.development_access_enabled
            )

        def test_missing_token_rejected(self):

            self.write_env(
                f"DEV_ACCOUNT_ID={self.account_id}\n"
            )

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_missing_account_rejected(self):

            self.write_env(
                f"DEV_ACCESS_TOKEN={self.token}\n"
            )

            with self.assertRaises(APIConfigurationError):

                load_api_settings(self.env_file)

        def test_invalid_account_id_rejected(self):

            for account in (
                "INVALID_UUID",
                "00000000-0000-0000-0000-000000000000"
            ):

                self.write_env(
                    f"DEV_ACCOUNT_ID={account}\n"
                    f"DEV_ACCESS_TOKEN={self.token}\n"
                )

                with self.assertRaises(APIConfigurationError):

                    load_api_settings(self.env_file)

        def test_invalid_access_token_rejected(self):

            self.write_env(
                f"DEV_ACCOUNT_ID={self.account_id}\n"
                "DEV_ACCESS_TOKEN=PRIVATE_INVALID_TOKEN\n"
            )

            with self.assertRaises(
                APIConfigurationError
            ) as captured:

                load_api_settings(self.env_file)

            self.assertNotIn(
                "PRIVATE_INVALID_TOKEN",
                str(captured.exception)
            )

        def test_access_token_masked(self):

            settings = APISettings(
                dev_account_id=self.account_id,
                dev_access_token=self.token
            )

            self.assertNotIn(
                self.token,
                repr(settings)
            )

            self.assertNotIn(
                self.token,
                settings.model_dump_json()
            )

        def test_development_environment_priority(self):

            self.write_env(
                f"DEV_ACCOUNT_ID={self.account_id}\n"
                f"DEV_ACCESS_TOKEN={self.token}\n"
            )

            replacement_token = secrets.token_hex(32)

            os.environ["DEV_ACCESS_TOKEN"] = replacement_token

            settings = load_api_settings(self.env_file)

            self.assertEqual(
                settings.dev_access_token.get_secret_value(),
                replacement_token
            )

    unittest.main(verbosity=2)