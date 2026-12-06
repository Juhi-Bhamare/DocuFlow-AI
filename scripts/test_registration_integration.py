# DOCUFLOW AI - END-TO-END REGISTRATION INTEGRATION TEST

import re
import secrets
import unittest

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.main import create_app

from backend.app.db.user_model import User

from backend.app.db.pending_registration_model import (
    PendingRegistration
)

from backend.app.services.password_service import (
    PasswordService
)

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.sms_delivery_service import (
    LocalSMSDeliveryService
)

from backend.app.services.sms_delivery_config import (
    load_sms_delivery_settings
)


# ==========================================
# 1. INTEGRATION TEST CONFIGURATION
# ==========================================

TEST_CLIENT_IP = "192.0.2.150"

OTP_PATTERN = re.compile(
    r"(?<![0-9])[0-9]{6}(?![0-9])"
)


# ==========================================
# 2. REGISTRATION INTEGRATION TEST
# ==========================================

class RegistrationIntegrationTests(unittest.TestCase):

    def setUp(self):

        sms_settings = load_sms_delivery_settings()

        self.assertIn(
            sms_settings.app_env,
            ("development", "test"),
            "Integration tests are restricted to local environments."
        )

        self.assertEqual(
            sms_settings.mode,
            "local_simulated"
        )

        self.application = create_app()

        self.client = TestClient(
            self.application,
            client=(TEST_CLIENT_IP, 12345),
            raise_server_exceptions=False
        )

        self.client.__enter__()

        self.addCleanup(
            self.client.__exit__,
            None,
            None,
            None
        )

        self.database = self.application.state.database

        self.services = (
            self.application.state.auth_services
        )

        self.prefix = (
            self.application.state.settings.api_prefix
        )

        self.assertIsNotNone(self.database)
        self.assertIsNotNone(self.services)

        self.assertIsInstance(
            self.services.sms_delivery,
            LocalSMSDeliveryService
        )

        # Create unique synthetic registration details.

        self.run_id = uuid4().hex[:12]

        self.email = (
            f"docuflow.integration.{self.run_id}@example.com"
        )

        self.phone_number = (
            "+919"
            + str(secrets.randbelow(10**9)).zfill(9)
        )

        self.full_name = "DocuFlow Integration Test"

        self.password = (
            "Integration-Secure!"
            + secrets.token_hex(12)
        )

        self.registration_token = None
        self.registration_id = None
        self.user_id = None

    # ======================================
    # 3. SAFE RESPONSE ASSERTION
    # ======================================

    def assert_status(
        self,
        response,
        expected_status
    ):

        if response.status_code != expected_status:

            error_code = "UNKNOWN_ERROR"

            try:

                error_code = (
                    response.json()
                    .get("error", {})
                    .get("code", "UNKNOWN_ERROR")
                )

            except (ValueError, AttributeError):

                pass

            self.fail(
                f"Expected HTTP {expected_status}; "
                f"received HTTP {response.status_code}. "
                f"Error: {error_code}"
            )

    def assert_no_store(self, response):

        self.assertEqual(
            response.headers.get("Cache-Control"),
            "no-store"
        )

    # ======================================
    # 4. CHECK LIVE DATABASE READINESS
    # ======================================

    def check_readiness(self):

        response = self.client.get(
            f"{self.prefix}/health/ready"
        )

        self.assert_status(response, 200)

        self.assertEqual(
            response.json(),
            {
                "status": "ready",
                "database": "available"
            }
        )

        print("PASS: PostgreSQL readiness verified.")

    # ======================================
    # 5. START REGISTRATION
    # ======================================

    def start_registration(self):

        response = self.client.post(
            f"{self.prefix}/auth/register/start",
            json={
                "full_name": self.full_name,
                "email": self.email,
                "phone_number": self.phone_number
            }
        )

        self.assert_status(response, 201)

        data = response.json()

        self.registration_token = data[
            "registration_token"
        ]

        self.assertRegex(
            self.registration_token,
            r"^[0-9a-f]{64}$"
        )

        self.assert_no_store(response)

        self.headers = {
            "Authorization": (
                f"Bearer {self.registration_token}"
            )
        }

        token_hash = TokenService().hash_token(
            self.registration_token,
            TokenPurpose.REGISTRATION
        )

        with self.database.session_factory() as session:

            registration = session.execute(
                select(PendingRegistration).where(
                    PendingRegistration.registration_token_hash
                    == token_hash
                )
            ).scalar_one()

            self.registration_id = registration.id

            self.assertEqual(
                registration.email,
                self.email
            )

            self.assertEqual(
                registration.phone_number,
                self.phone_number
            )

            self.assertIsNone(
                registration.email_verified_at
            )

            self.assertIsNone(
                registration.phone_verified_at
            )

            self.assertIsNone(
                registration.consumed_at
            )

        print("PASS: Registration token issued.")
        print("PASS: Pending registration persisted.")

    # ======================================
    # 6. REQUEST EMAIL OTP
    # ======================================

    def request_email_otp(self):

        response = self.client.post(
            f"{self.prefix}/auth/register/otp/request",
            headers=self.headers,
            json={
                "channel": "email"
            }
        )

        self.assert_status(response, 200)
        self.assert_no_store(response)

        data = response.json()

        self.assertEqual(
            data["channel"],
            "email"
        )

        self.assertEqual(
            set(data),
            {
                "challenge_id",
                "channel",
                "expires_at"
            }
        )

        self.email_challenge_id = data[
            "challenge_id"
        ]

        print("PASS: Email OTP issued.")

        print()
        print("=" * 65)
        print("EMAIL VERIFICATION REQUIRED")
        print("=" * 65)
        print("Open Mailpit: http://localhost:8025")
        print(f"Find the email addressed to: {self.email}")
        print("Enter the six-digit verification code below.")
        print("=" * 65)

    # ======================================
    # 7. VERIFY EMAIL OTP
    # ======================================

    def verify_email_otp(self):

        code = input(
            "Email OTP: "
        ).strip()

        self.assertRegex(
            code,
            r"^[0-9]{6}$"
        )

        response = self.client.post(
            f"{self.prefix}/auth/register/otp/verify",
            headers=self.headers,
            json={
                "challenge_id": self.email_challenge_id,
                "channel": "email",
                "code": code
            }
        )

        self.assert_status(response, 200)
        self.assert_no_store(response)

        self.assertTrue(
            response.json()["verified"]
        )

        with self.database.session_factory() as session:

            registration = session.get(
                PendingRegistration,
                self.registration_id
            )

            self.assertIsNotNone(
                registration.email_verified_at
            )

            self.assertIsNone(
                registration.phone_verified_at
            )

        print("PASS: Mailpit email OTP received.")
        print("PASS: Email OTP verified.")
        print("PASS: Email verification persisted.")

    # ======================================
    # 8. REJECT PREMATURE ACCOUNT CREATION
    # ======================================

    def reject_unverified_account(self):

        response = self.client.post(
            f"{self.prefix}/auth/register/complete",
            headers=self.headers,
            json={
                "password": self.password
            }
        )

        self.assert_status(response, 401)
        self.assert_no_store(response)

        print(
            "PASS: Account creation blocked "
            "before mobile verification."
        )

    # ======================================
    # 9. REQUEST SIMULATED SMS OTP
    # ======================================

    def request_sms_otp(self):

        sms_service = self.services.sms_delivery

        # Clear only the inbox belonging to this
        # isolated application instance.

        sms_service.drain_messages()

        response = self.client.post(
            f"{self.prefix}/auth/register/otp/request",
            headers=self.headers,
            json={
                "channel": "sms"
            }
        )

        self.assert_status(response, 200)
        self.assert_no_store(response)

        data = response.json()

        self.assertEqual(
            data["channel"],
            "sms"
        )

        self.assertEqual(
            set(data),
            {
                "challenge_id",
                "channel",
                "expires_at"
            }
        )

        self.sms_challenge_id = data[
            "challenge_id"
        ]

        self.assertEqual(
            sms_service.message_count(),
            1
        )

        messages = sms_service.drain_messages()

        self.assertEqual(
            len(messages),
            1
        )

        message = messages[0]

        self.assertEqual(
            message.recipient,
            self.phone_number
        )

        self.assertEqual(
            message.purpose,
            "registration"
        )

        matches = OTP_PATTERN.findall(
            message.body
        )

        self.assertEqual(
            len(matches),
            1
        )

        self.sms_code = matches[0]

        self.assertEqual(
            sms_service.message_count(),
            0
        )

        print("PASS: SMS OTP issued.")
        print("PASS: Simulated SMS received.")
        print("PASS: SMS retrieved from private application memory.")

    # ======================================
    # 10. VERIFY INCORRECT SMS OTP
    # ======================================

    def reject_incorrect_sms_otp(self):

        incorrect_code = (
            "000000"
            if self.sms_code != "000000"
            else "111111"
        )

        response = self.client.post(
            f"{self.prefix}/auth/register/otp/verify",
            headers=self.headers,
            json={
                "challenge_id": self.sms_challenge_id,
                "channel": "sms",
                "code": incorrect_code
            }
        )

        self.assert_status(response, 200)

        data = response.json()

        self.assertFalse(
            data["verified"]
        )

        self.assertGreater(
            data["remaining_attempts"],
            0
        )

        self.assert_no_store(response)

        print("PASS: Incorrect SMS OTP rejected.")

    # ======================================
    # 11. VERIFY CORRECT SMS OTP
    # ======================================

    def verify_sms_otp(self):

        response = self.client.post(
            f"{self.prefix}/auth/register/otp/verify",
            headers=self.headers,
            json={
                "challenge_id": self.sms_challenge_id,
                "channel": "sms",
                "code": self.sms_code
            }
        )

        self.assert_status(response, 200)
        self.assert_no_store(response)

        self.assertTrue(
            response.json()["verified"]
        )

        with self.database.session_factory() as session:

            registration = session.get(
                PendingRegistration,
                self.registration_id
            )

            self.assertIsNotNone(
                registration.email_verified_at
            )

            self.assertIsNotNone(
                registration.phone_verified_at
            )

            self.assertLessEqual(
                registration.email_verified_at,
                registration.phone_verified_at
            )

        print("PASS: SMS OTP verified.")
        print("PASS: Mobile verification persisted.")

    # ======================================
    # 12. COMPLETE REGISTRATION
    # ======================================

    def complete_registration(self):

        response = self.client.post(
            f"{self.prefix}/auth/register/complete",
            headers=self.headers,
            json={
                "password": self.password
            }
        )

        self.assert_status(response, 201)
        self.assert_no_store(response)

        data = response.json()

        self.user_id = UUID(
            data["user_id"]
        )

        self.assertTrue(
            data["is_active"]
        )

        self.assertEqual(
            set(data),
            {
                "user_id",
                "created_at",
                "is_active"
            }
        )

        self.assertNotIn(
            self.password,
            response.text
        )

        self.assertNotIn(
            self.registration_token,
            response.text
        )

        print("PASS: Verified user account created.")

    # ======================================
    # 13. VERIFY DATABASE PERSISTENCE
    # ======================================

    def verify_database_persistence(self):

        with self.database.session_factory() as session:

            user = session.get(
                User,
                self.user_id
            )

            self.assertIsNotNone(user)

            self.assertEqual(
                user.full_name,
                self.full_name
            )

            self.assertEqual(
                user.email,
                self.email
            )

            self.assertEqual(
                user.phone_number,
                self.phone_number
            )

            self.assertTrue(
                user.is_active
            )

            self.assertIsNotNone(
                user.email_verified_at
            )

            self.assertIsNotNone(
                user.phone_verified_at
            )

            self.assertNotEqual(
                user.password_hash,
                self.password
            )

            self.assertTrue(
                user.password_hash.startswith(
                    "$argon2id$"
                )
            )

            self.assertTrue(
                PasswordService().verify_password(
                    self.password,
                    user.password_hash
                )
            )

            registration = session.get(
                PendingRegistration,
                self.registration_id
            )

            self.assertIsNotNone(
                registration.consumed_at
            )

            self.assertEqual(
                user.email_verified_at,
                registration.email_verified_at
            )

            self.assertEqual(
                user.phone_verified_at,
                registration.phone_verified_at
            )

        print("PASS: User persisted in PostgreSQL.")
        print("PASS: Argon2id password hash verified.")
        print("PASS: Verification timestamps preserved.")
        print("PASS: Registration token consumed.")

    # ======================================
    # 14. REGISTRATION REPLAY PROTECTION
    # ======================================

    def verify_replay_protection(self):

        response = self.client.post(
            f"{self.prefix}/auth/register/complete",
            headers=self.headers,
            json={
                "password": self.password
            }
        )

        self.assert_status(response, 401)
        self.assert_no_store(response)

        self.assertEqual(
            response.headers.get("WWW-Authenticate"),
            "Bearer"
        )

        response = self.client.post(
            f"{self.prefix}/auth/register/otp/request",
            headers=self.headers,
            json={
                "channel": "sms"
            }
        )

        self.assert_status(response, 401)

        print("PASS: Account creation replay rejected.")
        print("PASS: Consumed token cannot request OTPs.")

    # ======================================
    # 15. COMPLETE INTEGRATION WORKFLOW
    # ======================================

    def test_complete_registration_workflow(self):

        print()
        print("Starting registration integration test...")
        print()

        self.check_readiness()

        self.start_registration()

        self.request_email_otp()

        self.verify_email_otp()

        self.reject_unverified_account()

        self.request_sms_otp()

        self.reject_incorrect_sms_otp()

        self.verify_sms_otp()

        self.complete_registration()

        self.verify_database_persistence()

        self.verify_replay_protection()

        print()
        print("=" * 65)
        print("REGISTRATION INTEGRATION SUMMARY")
        print("=" * 65)
        print("PostgreSQL connectivity: VERIFIED")
        print("Pending registration persistence: VERIFIED")
        print("Email delivery: VERIFIED")
        print("Email verification: VERIFIED")
        print("Simulated SMS delivery: VERIFIED")
        print("Incorrect OTP rejection: VERIFIED")
        print("Mobile verification: VERIFIED")
        print("Premature account creation: BLOCKED")
        print("User account creation: VERIFIED")
        print("Argon2id password hashing: VERIFIED")
        print("Registration token consumption: VERIFIED")
        print("Registration replay protection: VERIFIED")
        print("=" * 65)

        print()
        print("Synthetic test record identifiers:")
        print(f"Registration ID: {self.registration_id}")
        print(f"User ID: {self.user_id}")
        print()
        print(
            "Test records retained for controlled "
            "database inspection and cleanup."
        )


# ==========================================
# 16. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - REGISTRATION INTEGRATION TEST")
    print("=" * 65)

    unittest.main(verbosity=2)