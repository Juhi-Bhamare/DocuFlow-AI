# DOCUFLOW AI - LIVE LOGIN CREDENTIAL TESTS

import secrets
import unittest

from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import (
    select,
    delete,
    func,
    text,
    tuple_
)

from backend.app.db.model_registry import (
    User,
    AuthRateLimit
)

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.auth_config import AuthSettings

from backend.app.services.password_service import (
    PasswordService
)

from backend.app.services.rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from backend.app.services.login_credential_service import (
    LoginCredentialService,
    InvalidLoginCredentials,
    LoginRateLimitError
)


EXPECTED_REVISION = "e91c6b8a207f"


class LiveLoginCredentialTests(unittest.TestCase):

    # ==========================================
    # 1. DATABASE SAFETY VERIFICATION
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
                    "Unexpected database revision."
                )

        print("Database identity: VERIFIED")
        print("Migration revision: VERIFIED")

    # ==========================================
    # 2. ISOLATED TEST ENVIRONMENT
    # ==========================================

    def setUp(self):

        self.settings = AuthSettings(
            otp_secret_key=SecretStr(
                secrets.token_hex(32)
            )
        )

        self.rate_limiter = RateLimitService(
            database=self.database,
            secret_key=secrets.token_bytes(32)
        )

        self.passwords = PasswordService()

        self.service = LoginCredentialService(
            database=self.database,
            settings=self.settings,
            rate_limiter=self.rate_limiter
        )

        self.email = (
            f"login-test-{uuid4().hex}"
            "@example.com"
        )

        self.unknown_email = (
            f"unknown-{uuid4().hex}"
            "@example.com"
        )

        self.password = secrets.token_urlsafe(32)

        self.wrong_password = (
            "Incorrect-Synthetic-Password-2026!"
        )

        self.ip = "192.0.2.10"
        self.other_ip = "192.0.2.11"

        self.user_ids = []
        self.rate_buckets = set()

        self.addCleanup(self.cleanup_records)

        for ip in (self.ip, self.other_ip):

            self.track_bucket(
                "login_ip",
                ip
            )

        for email in (
            self.email,
            self.unknown_email
        ):

            self.track_bucket(
                "login_email",
                email
            )

        self.user_id = self.create_user()

    # ==========================================
    # 3. TRACK SYNTHETIC RATE LIMIT COUNTERS
    # ==========================================

    def track_bucket(self, scope, subject):

        subject_hash = self.rate_limiter.hash_subject(
            scope,
            subject
        )

        self.rate_buckets.add(
            (scope, subject_hash)
        )

    def counter(self, scope, subject):

        subject_hash = self.rate_limiter.hash_subject(
            scope,
            subject
        )

        with self.database.engine.connect() as connection:

            return connection.execute(
                select(
                    func.coalesce(
                        func.sum(
                            AuthRateLimit.request_count
                        ),
                        0
                    )
                ).where(
                    AuthRateLimit.scope == scope,
                    AuthRateLimit.subject_hash
                    == subject_hash
                )
            ).scalar_one()

    # ==========================================
    # 4. CREATE SYNTHETIC VERIFIED ACCOUNT
    # ==========================================

    def create_user(self):

        user_id = uuid4()

        self.user_ids.append(user_id)

        password_hash = (
            self.passwords.hash_password(
                self.password
            )
        )

        candidates = [
            f"+1202555{number:04d}"
            for number in range(100, 200)
        ]

        with self.database.transaction() as session:

            used_numbers = set(
                session.execute(
                    select(User.phone_number).where(
                        User.phone_number.in_(
                            candidates
                        )
                    )
                ).scalars().all()
            )

            available = [
                number
                for number in candidates
                if number not in used_numbers
            ]

            if not available:

                raise RuntimeError(
                    "No unused synthetic phone numbers."
                )

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            user = User(
                id=user_id,
                full_name="Synthetic Login Test User",
                email=self.email,
                phone_number=secrets.choice(
                    available
                ),
                password_hash=password_hash,
                email_verified_at=now,
                phone_verified_at=now,
                is_active=True,
                created_at=now,
                updated_at=now
            )

            session.add(user)

        return user_id

    # ==========================================
    # 5. LOGIN HELPER
    # ==========================================

    def login(self, **overrides):

        arguments = {
            "email": self.email,
            "password": self.password,
            "client_ip": self.ip
        }

        arguments.update(overrides)

        return self.service.authenticate(
            **arguments
        )

    # ==========================================
    # 6. SAFE CLEANUP
    # ==========================================

    def cleanup_records(self):

        counter_condition = tuple_(
            AuthRateLimit.scope,
            AuthRateLimit.subject_hash
        ).in_(sorted(self.rate_buckets))

        with self.database.transaction() as session:

            if self.user_ids:

                session.execute(
                    delete(User).where(
                        User.id.in_(
                            self.user_ids
                        )
                    )
                )

            session.execute(
                delete(AuthRateLimit).where(
                    counter_condition
                )
            )

        with self.database.engine.connect() as connection:

            user_count = connection.execute(
                select(func.count())
                .select_from(User)
                .where(
                    User.id.in_(
                        self.user_ids
                    )
                )
            ).scalar_one()

            counter_count = connection.execute(
                select(func.count())
                .select_from(AuthRateLimit)
                .where(counter_condition)
            ).scalar_one()

            self.assertEqual(user_count, 0)
            self.assertEqual(counter_count, 0)

    # ==========================================
    # 7. SUCCESSFUL LOGIN
    # ==========================================

    def test_correct_credentials_and_normalization(self):

        proof = self.login(
            email=self.email.upper()
        )

        self.assertEqual(
            proof.user_id,
            self.user_id
        )

        self.assertEqual(
            proof.email,
            self.email
        )

        self.assertNotIn(
            proof.password_hash,
            repr(proof)
        )

        self.assertEqual(
            self.counter(
                "login_ip",
                self.ip
            ),
            1
        )

        self.assertEqual(
            self.counter(
                "login_email",
                self.email
            ),
            1
        )

        with self.database.transaction() as session:

            user = self.service.lock_verified_user(
                session,
                proof
            )

            self.assertEqual(
                user.id,
                self.user_id
            )

            self.assertTrue(user.is_active)

        print("\nVerified credential proof: ACCEPTED")

    # ==========================================
    # 8. INCORRECT PASSWORD
    # ==========================================

    def test_incorrect_password_rejected(self):

        with self.assertRaises(
            InvalidLoginCredentials
        ) as captured:

            self.login(
                password=self.wrong_password
            )

        self.assertEqual(
            str(captured.exception),
            "Invalid email or password."
        )

        self.assertEqual(
            self.counter(
                "login_email",
                self.email
            ),
            1
        )

    # ==========================================
    # 9. ACCOUNT ENUMERATION PROTECTION
    # ==========================================

    def test_unknown_account_generic_response(self):

        with self.assertRaises(
            InvalidLoginCredentials
        ) as unknown:

            self.login(
                email=self.unknown_email
            )

        with self.assertRaises(
            InvalidLoginCredentials
        ) as incorrect:

            self.login(
                password=self.wrong_password
            )

        self.assertEqual(
            str(unknown.exception),
            str(incorrect.exception)
        )

        self.assertEqual(
            self.counter(
                "login_email",
                self.unknown_email
            ),
            1
        )

        self.assertEqual(
            self.counter(
                "login_ip",
                self.ip
            ),
            2
        )

    # ==========================================
    # 10. INACTIVE ACCOUNT PROTECTION
    # ==========================================

    def test_inactive_account_rejected(self):

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.user_id
            )

            user.is_active = False

        with self.assertRaises(
            InvalidLoginCredentials
        ) as captured:

            self.login()

        self.assertEqual(
            str(captured.exception),
            "Invalid email or password."
        )

    # ==========================================
    # 11. INVALID EMAIL STILL CONSUMES QUOTA
    # ==========================================

    def test_invalid_email_consumes_ip_quota(self):

        with self.assertRaises(
            InvalidLoginCredentials
        ):

            self.login(
                email="invalid-email"
            )

        self.assertEqual(
            self.counter(
                "login_ip",
                self.ip
            ),
            1
        )

        self.assertEqual(
            self.counter(
                "login_email",
                self.email
            ),
            0
        )

    # ==========================================
    # 12. PERSISTENT EMAIL RATE LIMITING
    # ==========================================

    def test_email_quota_persists_across_ips(self):

        for _ in range(5):

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.login(
                    password=self.wrong_password
                )

        # Even a correct password from another
        # IP must respect the existing email quota.

        with self.assertRaises(
            LoginRateLimitError
        ) as captured:

            self.login(
                client_ip=self.other_ip
            )

        self.assertGreater(
            captured.exception.retry_after_seconds,
            0
        )

        self.assertEqual(
            self.counter(
                "login_email",
                self.email
            ),
            5
        )

        self.assertEqual(
            self.counter(
                "login_ip",
                self.other_ip
            ),
            1
        )

        print("\nPersistent email quota: VERIFIED")
        print("Changing client IP does not reset email quota.")

    # ==========================================
    # 13. IP RATE LIMITING
    # ==========================================

    def test_ip_quota_blocks_login(self):

        request = RateLimitRequest(
            "login_ip",
            self.ip
        )

        for _ in range(30):

            decision = self.rate_limiter.reserve(
                [request]
            )

            self.assertTrue(decision.allowed)

        with self.assertRaises(
            LoginRateLimitError
        ):

            self.login()

        self.assertEqual(
            self.counter(
                "login_ip",
                self.ip
            ),
            30
        )

        self.assertEqual(
            self.counter(
                "login_email",
                self.email
            ),
            0
        )

    # ==========================================
    # 14. PASSWORD CHANGE REVALIDATION
    # ==========================================

    def test_changed_password_invalidates_proof(self):

        proof = self.login()

        new_password = secrets.token_urlsafe(32)

        new_hash = self.passwords.hash_password(
            new_password
        )

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.user_id
            )

            user.password_hash = new_hash

        with self.assertRaises(
            InvalidLoginCredentials
        ):

            with self.database.transaction() as session:

                self.service.lock_verified_user(
                    session,
                    proof
                )

        # The original password must no longer work.

        with self.assertRaises(
            InvalidLoginCredentials
        ):

            self.login()

        new_proof = self.login(
            password=new_password
        )

        self.assertEqual(
            new_proof.user_id,
            self.user_id
        )

        print("\nStale credential proof: REJECTED")
        print("Updated password: ACCEPTED")

    # ==========================================
    # 15. ACCOUNT DEACTIVATION REVALIDATION
    # ==========================================

    def test_deactivated_account_invalidates_proof(self):

        proof = self.login()

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.user_id
            )

            user.is_active = False

        with self.assertRaises(
            InvalidLoginCredentials
        ):

            with self.database.transaction() as session:

                self.service.lock_verified_user(
                    session,
                    proof
                )


# ==========================================
# 16. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE LOGIN CREDENTIAL TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL LOGIN CREDENTIAL TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Correct credential verification: VERIFIED")
    print("Email normalization: VERIFIED")
    print("Incorrect password rejection: VERIFIED")
    print("Generic invalid login response: VERIFIED")
    print("Inactive account rejection: VERIFIED")
    print("Persistent email rate limiting: VERIFIED")
    print("Persistent IP rate limiting: VERIFIED")
    print("Password change revalidation: VERIFIED")
    print("Account deactivation revalidation: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Authentication sessions created: 0")
    print("Live Login Credential Tests: PASSED")
    print("=" * 65)