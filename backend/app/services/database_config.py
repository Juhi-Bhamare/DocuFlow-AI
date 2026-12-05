# DOCUFLOW AI - DATABASE CONFIGURATION SERVICE

import os
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from unittest.mock import patch

from dotenv import dotenv_values

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    field_validator
)

from sqlalchemy.engine import URL


# ==========================================
# 1. CONFIGURATION FILE LOCATION
# ==========================================

# Resolve the project root independently of the
# terminal's current working directory.

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


# ==========================================
# 2. CUSTOM EXCEPTION
# ==========================================

class DatabaseConfigurationError(Exception):
    """Raised when database configuration is invalid."""


# ==========================================
# 3. VALIDATED DATABASE SETTINGS
# ==========================================

NonEmptyText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1
    )
]


class DatabaseSettings(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True
    )

    # Database connection details.

    db_host: NonEmptyText = "localhost"

    db_port: int = Field(
        default=5432,
        ge=1,
        le=65535
    )

    db_name: NonEmptyText = "docuflow_ai"

    db_user: NonEmptyText = "docuflow_app"

    # SecretStr masks the password in normal
    # model representations and JSON serialization.

    db_password: SecretStr

    db_schema: str = Field(
        default="docuflow",
        pattern=r"^[a-z_][a-z0-9_]{0,62}$"
    )

    # Connection pool settings.

    db_pool_size: int = Field(
        default=5,
        ge=1,
        le=50
    )

    db_max_overflow: int = Field(
        default=5,
        ge=0,
        le=50
    )

    db_pool_timeout: int = Field(
        default=30,
        ge=1,
        le=300
    )

    db_pool_recycle: int = Field(
        default=1800,
        ge=1
    )

    db_connect_timeout: int = Field(
        default=10,
        ge=1,
        le=120
    )

    @field_validator("db_password")
    @classmethod
    def validate_password(cls, password: SecretStr) -> SecretStr:

        value = password.get_secret_value()

        if not value.strip():
            raise ValueError(
                "Database password cannot be empty."
            )

        if value == "replace_with_your_password":
            raise ValueError(
                "Database password placeholder must be replaced."
            )

        if "\x00" in value:
            raise ValueError(
                "Database password contains an invalid character."
            )

        return password

    def build_database_url(self) -> URL:
        """
        Build a SQLAlchemy connection URL safely.

        Do not construct the URL manually because
        passwords may contain special characters.
        """

        return URL.create(
            drivername="postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name
        )


# ==========================================
# 4. CONFIGURATION LOADER
# ==========================================

def load_database_settings(
    env_file: str | Path = DEFAULT_ENV_FILE
) -> DatabaseSettings:

    path = Path(env_file)

    try:

        if path.exists():

            if not path.is_file():
                raise DatabaseConfigurationError(
                    "Configuration path is not a file."
                )

            # Disable interpolation so passwords
            # containing ${...} remain unchanged.

            file_values = dotenv_values(
                dotenv_path=path,
                encoding="utf-8-sig",
                interpolate=False
            )

        else:
            file_values = {}

    except (OSError, UnicodeError):

        raise DatabaseConfigurationError(
            "Database configuration file could not be read."
        ) from None

    settings = {}

    # Read only database-related settings.
    # Other application settings will be handled later.

    for field_name in DatabaseSettings.model_fields:

        environment_name = field_name.upper()

        # Real environment variables take precedence
        # over values stored inside the .env file.

        if environment_name in os.environ:

            settings[field_name] = os.environ[
                environment_name
            ]

        elif environment_name in file_values:

            settings[field_name] = file_values[
                environment_name
            ]

    try:

        return DatabaseSettings.model_validate(settings)

    except ValidationError as exc:

        # Report invalid field names only.
        # Never include raw configuration values.

        invalid_fields = sorted({
            str(error["loc"][0])
            for error in exc.errors(
                include_input=False,
                include_context=False,
                include_url=False
            )
        })

        raise DatabaseConfigurationError(
            "Missing or invalid database settings: "
            + ", ".join(invalid_fields)
        ) from None


# ==========================================
# 5. AUTOMATED TESTS
# ==========================================

class DatabaseConfigurationTests(unittest.TestCase):

    def setUp(self):

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.env_file = (
            Path(self.temp.name) / ".env"
        )

        # Isolate the tests from real credentials
        # configured on the development machine.

        environment_patch = patch.dict(
            os.environ,
            {},
            clear=True
        )

        environment_patch.start()
        self.addCleanup(environment_patch.stop)

    def write_config(self, content: str):

        self.env_file.write_text(
            content,
            encoding="utf-8"
        )

    def test_default_configuration(self):

        self.write_config(
            "DB_PASSWORD='synthetic_test_password'\n"
        )

        settings = load_database_settings(self.env_file)

        self.assertEqual(settings.db_host, "localhost")
        self.assertEqual(settings.db_port, 5432)
        self.assertEqual(settings.db_name, "docuflow_ai")
        self.assertEqual(settings.db_user, "docuflow_app")
        self.assertEqual(settings.db_schema, "docuflow")

    def test_custom_configuration(self):

        self.write_config(
            "DB_PASSWORD='synthetic_test_password'\n"
            "DB_PORT=5433\n"
            "DB_POOL_SIZE=3\n"
        )

        settings = load_database_settings(self.env_file)

        self.assertEqual(settings.db_port, 5433)
        self.assertEqual(settings.db_pool_size, 3)

    def test_environment_override(self):

        self.write_config(
            "DB_PASSWORD='synthetic_test_password'\n"
            "DB_PORT=5432\n"
        )

        os.environ["DB_PORT"] = "5434"

        settings = load_database_settings(self.env_file)

        self.assertEqual(settings.db_port, 5434)

    def test_environment_only_configuration(self):

        os.environ["DB_PASSWORD"] = "synthetic_test_password"

        settings = load_database_settings(self.env_file)

        self.assertEqual(settings.db_port, 5432)

    def test_missing_password_rejection(self):

        self.write_config("DB_PORT=5432\n")

        with self.assertRaisesRegex(
            DatabaseConfigurationError,
            "db_password"
        ):

            load_database_settings(self.env_file)

    def test_invalid_password_rejection(self):

        for password in [
            "",
            "   ",
            "replace_with_your_password"
        ]:

            with self.subTest(password=password):

                self.write_config(
                    f"DB_PASSWORD='{password}'\n"
                )

                with self.assertRaises(
                    DatabaseConfigurationError
                ):

                    load_database_settings(self.env_file)

    def test_invalid_database_settings(self):

        invalid_settings = [
            "DB_PORT=70000",
            "DB_PORT=invalid",
            "DB_POOL_SIZE=0",
            "DB_MAX_OVERFLOW=-1",
            "DB_CONNECT_TIMEOUT=0",
            "DB_SCHEMA=invalid-schema"
        ]

        for invalid_setting in invalid_settings:

            with self.subTest(setting=invalid_setting):

                self.write_config(
                    "DB_PASSWORD='synthetic_test_password'\n"
                    + invalid_setting
                    + "\n"
                )

                with self.assertRaises(
                    DatabaseConfigurationError
                ):

                    load_database_settings(self.env_file)

    def test_special_password_characters(self):

        password = "Example@123:/#%${VALUE}"

        self.write_config(
            f"DB_PASSWORD='{password}'\n"
        )

        settings = load_database_settings(self.env_file)

        url = settings.build_database_url()

        self.assertEqual(
            url.password,
            password
        )

        self.assertEqual(
            url.drivername,
            "postgresql+psycopg"
        )

    def test_password_masking(self):

        password = "synthetic_secret_123"

        self.write_config(
            f"DB_PASSWORD='{password}'\n"
        )

        settings = load_database_settings(self.env_file)

        self.assertNotIn(password, repr(settings))

        self.assertNotIn(
            password,
            settings.model_dump_json()
        )

        self.assertNotIn(
            password,
            str(settings.build_database_url())
        )

    def test_validation_error_secret_protection(self):

        password = "synthetic_secret_123"

        self.write_config(
            f"DB_PASSWORD='{password}'\n"
            "DB_PORT=invalid\n"
        )

        with self.assertRaises(
            DatabaseConfigurationError
        ) as context:

            load_database_settings(self.env_file)

        self.assertNotIn(
            password,
            str(context.exception)
        )


# ==========================================
# 6. RUN TESTS AND VERIFY LOCAL CONFIGURATION
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - DATABASE CONFIGURATION TEST")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():
        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("LOCAL DATABASE CONFIGURATION")
    print("=" * 65)

    try:

        settings = load_database_settings()

    except DatabaseConfigurationError as exc:

        print("Configuration validation: FAILED")
        print(str(exc))

        raise SystemExit(1)

    print("Host:", settings.db_host)
    print("Port:", settings.db_port)
    print("Database:", settings.db_name)
    print("Username:", settings.db_user)
    print("Schema:", settings.db_schema)
    print("Password: CONFIGURED (hidden)")
    print("Pool size:", settings.db_pool_size)
    print("Maximum overflow:", settings.db_max_overflow)
    print("Pool timeout:", settings.db_pool_timeout)
    print("Pool recycle:", settings.db_pool_recycle)
    print("Connection timeout:", settings.db_connect_timeout)

    print(
        "Database URL:",
        settings.build_database_url().render_as_string(
            hide_password=True
        )
    )

    print("\nConfiguration validation: PASSED")
    print("=" * 65)
