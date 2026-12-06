# DOCUFLOW AI - LIVE AUTHENTICATION CONTAINER TESTS

import unittest

from unittest.mock import patch

from sqlalchemy import text

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.auth_config import (
    load_auth_settings
)

from backend.app.services.rate_limit_config import (
    load_rate_limit_settings
)

from backend.app.services.email_delivery_config import (
    load_email_delivery_settings
)

from backend.app.services.sms_delivery_config import (
    load_sms_delivery_settings
)

from backend.app.services.sms_delivery_service import (
    LocalSMSDeliveryService
)

from backend.app.services.auth_service_container import (
    AuthenticationServices,
    build_auth_services
)


EXPECTED_REVISION = "77b5c50b4b75"


class LiveAuthenticationContainerTests(unittest.TestCase):

    # ==========================================
    # 1. DATABASE AND CONFIGURATION SAFETY
    # ==========================================

    @classmethod
    def setUpClass(cls):

        cls.database = DatabaseConnection()

        cls.addClassCleanup(cls.database.dispose)

        with cls.database.engine.connect() as connection:

            identity = connection.execute(
                text("""
                    SELECT
                        current_database(),
                        current_user,
                        current_schema()
                """)
            ).one()

            if tuple(identity) != (
                "docuflow_ai",
                "docuflow_app",
                "docuflow"
            ):

                raise RuntimeError(
                    "Unexpected database identity."
                )

            revision = connection.execute(
                text("""
                    SELECT version_num
                    FROM docuflow.alembic_version
                """)
            ).scalar_one()

            if revision != EXPECTED_REVISION:

                raise RuntimeError(
                    "Unexpected migration revision."
                )

        print("Database identity: VERIFIED")
        print("Migration revision: VERIFIED")

        # Load real configuration without
        # displaying credentials or secret keys.

        cls.auth_settings = load_auth_settings()

        cls.rate_settings = load_rate_limit_settings()

        cls.email_settings = load_email_delivery_settings()

        cls.sms_settings = load_sms_delivery_settings()

        # Refuse initialization if delivery
        # configuration is not local.

        if (
            cls.email_settings.host != "127.0.0.1"
            or cls.email_settings.port != 1025
            or cls.email_settings.mode != "local_plaintext"
            or cls.sms_settings.mode != "local_simulated"
        ):

            raise RuntimeError(
                "Expected local delivery configuration."
            )

        print("Authentication configuration: LOADED")
        print("Rate limit configuration: LOADED")
        print("Local email configuration: LOADED")
        print("Local SMS configuration: LOADED")

        # Guard against unintended database operations
        # during authentication service initialization.
        #
        # Configuration loaders and service constructors
        # remain real.

        with (
            patch.object(
                cls.database,
                "transaction",
                side_effect=AssertionError(
                    "Unexpected startup transaction."
                )
            ),

            patch.object(
                cls.database.engine,
                "connect",
                side_effect=AssertionError(
                    "Unexpected startup database connection."
                )
            ),

            patch.object(
                cls.database.engine,
                "begin",
                side_effect=AssertionError(
                    "Unexpected startup database transaction."
                )
            )
        ):

            cls.services = build_auth_services(
                cls.database
            )

        print("Authentication container: INITIALIZED")
        print("Unintended startup database operations: NONE")

    # ==========================================
    # 2. VERIFY CONTAINER INITIALIZATION
    # ==========================================

    def test_complete_container_initialization(self):

        self.assertIsInstance(
            self.services,
            AuthenticationServices
        )

        service_names = (
            "otp_challenges",
            "pending_registration",
            "registration_otp",
            "account_creation",
            "login_credentials",
            "sessions",
            "access_tokens",
            "refresh_tokens",
            "session_revocation",
            "recovery_request",
            "recovery_verification",
            "password_reset",
            "password_change"
        )

        for name in service_names:

            with self.subTest(service=name):

                self.assertIsNotNone(
                    getattr(self.services, name)
                )

        self.assertEqual(len(service_names), 13)

        print("\nAuthentication services initialized: 13")

    # ==========================================
    # 3. CONFIGURATION AND SECRET ISOLATION
    # ==========================================

    def test_real_configuration_loaded(self):

        self.assertEqual(
            self.services.settings,
            self.auth_settings
        )

        self.assertEqual(
            self.services.settings.otp_validity_seconds,
            300
        )

        self.assertEqual(
            self.services.settings.registration_lifetime_seconds,
            1800
        )

        self.assertEqual(
            self.services.settings.password_reset_lifetime_seconds,
            600
        )

        self.assertEqual(
            self.services.settings.access_token_lifetime_seconds,
            900
        )

    def test_independent_secret_keys(self):

        otp_key = (
            self.auth_settings.otp_secret_key
            .get_secret_value()
        )

        rate_key = (
            self.rate_settings.secret_key
            .get_secret_value()
        )

        # Use boolean assertions to avoid displaying
        # secret values in assertion failures.

        self.assertTrue(len(otp_key) == 64)

        self.assertTrue(len(rate_key) == 64)

        self.assertTrue(otp_key != rate_key)

        self.assertTrue(
            otp_key not in repr(self.services)
        )

        self.assertTrue(
            rate_key not in repr(self.services)
        )

        print("\nIndependent authentication secret keys: VERIFIED")

    # ==========================================
    # 4. SHARED DATABASE CONNECTION
    # ==========================================

    def test_shared_database_connection(self):

        self.assertIs(
            self.services.database,
            self.database
        )

        services = (
            self.services.pending_registration,
            self.services.account_creation,
            self.services.login_credentials,
            self.services.sessions,
            self.services.access_tokens,
            self.services.refresh_tokens,
            self.services.session_revocation,
            self.services.recovery_request,
            self.services.recovery_verification,
            self.services.password_reset,
            self.services.password_change
        )

        for service in services:

            self.assertIs(
                service._database,
                self.database
            )

        print("\nShared database connection: VERIFIED")

    # ==========================================
    # 5. SHARED HASHING CAPACITY
    # ==========================================

    def test_shared_hashing_capacity(self):

        slots = self.services.hash_slots

        services = (
            self.services.account_creation,
            self.services.login_credentials,
            self.services.password_reset,
            self.services.password_change
        )

        for service in services:

            self.assertIs(
                service._hash_slots,
                slots
            )

        configured_limit = (
            self.services.settings.password_hash_concurrency
        )

        acquired = 0

        try:

            for _ in range(configured_limit):

                self.assertTrue(
                    slots.acquire(blocking=False)
                )

                acquired += 1

            self.assertFalse(
                slots.acquire(blocking=False)
            )

        finally:

            for _ in range(acquired):

                slots.release()

        print(
            "\nShared hashing capacity:",
            configured_limit
        )

        print("Concurrency limit: VERIFIED")

    # ==========================================
    # 6. REAL PASSWORD HASHING ROUND TRIP
    # ==========================================

    def test_password_hashing_round_trip(self):

        synthetic_password = (
            "Synthetic-Container-Test-Password!"
        )

        protected = (
            self.services.account_creation
            ._hash_password(synthetic_password)
        )

        self.assertTrue(
            self.services.login_credentials
            ._verify_password(
                synthetic_password,
                protected
            )
        )

        self.assertFalse(
            self.services.login_credentials
            ._verify_password(
                "Incorrect-Synthetic-Password!",
                protected
            )
        )

        print("\nShared Argon2id hashing: VERIFIED")
        print("Cross-service password verification: VERIFIED")

    # ==========================================
    # 7. SHARED AUTHENTICATION DEPENDENCIES
    # ==========================================

    def test_shared_authentication_dependencies(self):

        services = (
            self.services.pending_registration,
            self.services.login_credentials,
            self.services.recovery_request,
            self.services.recovery_verification,
            self.services.password_reset
        )

        for service in services:

            self.assertIs(
                service._rate_limiter,
                self.services.rate_limiter
            )

        self.assertIs(
            self.services.sessions._credentials,
            self.services.login_credentials
        )

        self.assertIs(
            self.services.password_change._credentials,
            self.services.login_credentials
        )

        self.assertIs(
            self.services.recovery_request._challenge_service,
            self.services.otp_challenges
        )

        self.assertIs(
            self.services.recovery_verification._challenges,
            self.services.otp_challenges
        )

        self.assertIs(
            self.services.recovery_request._email_delivery,
            self.services.email_delivery
        )

        print("\nShared rate limiter: VERIFIED")
        print("Shared credential service: VERIFIED")
        print("Shared OTP service: VERIFIED")

    # ==========================================
    # 8. LOCAL DELIVERY SAFETY
    # ==========================================

    def test_local_delivery_configuration(self):

        self.assertEqual(
            self.email_settings.host,
            "127.0.0.1"
        )

        self.assertEqual(
            self.email_settings.port,
            1025
        )

        self.assertEqual(
            self.email_settings.mode,
            "local_plaintext"
        )

        self.assertIsNone(
            self.email_settings.username
        )

        self.assertIsNone(
            self.email_settings.password
        )

        self.assertIsInstance(
            self.services.sms_delivery,
            LocalSMSDeliveryService
        )

        self.assertEqual(
            self.services.sms_delivery.message_count(),
            0
        )

        print("\nEmail delivery: LOCAL MAILPIT")
        print("SMS delivery: LOCAL SIMULATOR")
        print("Pending simulated SMS messages: 0")

    # ==========================================
    # 9. DATABASE CONNECTION STILL AVAILABLE
    # ==========================================

    def test_database_connection_remains_available(self):

        with self.database.engine.connect() as connection:

            result = connection.execute(
                text("SELECT 1")
            ).scalar_one()

            self.assertEqual(result, 1)


# ==========================================
# 10. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE AUTH CONTAINER TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL AUTH CONTAINER TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Authentication services initialized: 13")
    print("Real configuration loading: VERIFIED")
    print("Independent secret keys: VERIFIED")
    print("Shared database connection: VERIFIED")
    print("Shared hashing capacity: VERIFIED")
    print("Cross-service password verification: VERIFIED")
    print("Shared rate limiter: VERIFIED")
    print("Shared OTP infrastructure: VERIFIED")
    print("Local email configuration: VERIFIED")
    print("Local SMS simulator: VERIFIED")
    print("Startup database side effects: NONE")
    print("Live Authentication Container Tests: PASSED")
    print("=" * 65)