# DOCUFLOW AI - LIVE RATE LIMIT CONCURRENCY TESTS

import secrets
import unittest

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import delete, select, func, text, tuple_

from backend.app.db.auth_rate_limit_model import AuthRateLimit

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)


TABLE = AuthRateLimit.__table__

EXPECTED_REVISION = "e91c6b8a207f"


class RateLimitConcurrencyTests(unittest.TestCase):

    # ==========================================
    # 1. DATABASE CONFIGURATION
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

    def setUp(self):

        # Use an independent temporary key.
        # Never consume actual application quotas.

        self.test_key = secrets.token_bytes(32)

        self.service = RateLimitService(
            database=self.database,
            secret_key=self.test_key
        )

        self.subjects = set()

        self.addCleanup(self.cleanup_test_records)

        self.email = (
            f"rate-test-{uuid4().hex}@example.com"
        )

        self.ip_address = "192.0.2.10"

    # ==========================================
    # 2. TEST HELPERS
    # ==========================================

    def database_time(self):

        with self.database.engine.connect() as connection:

            return connection.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

    def make_request(self, scope, subject):

        subject_hash = self.service.hash_subject(
            scope,
            subject
        )

        self.subjects.add(
            (scope, subject_hash)
        )

        return RateLimitRequest(
            scope=scope,
            subject=subject
        )

    def get_counter(self, request):

        subject_hash = self.service.hash_subject(
            request.scope,
            request.subject
        )

        with self.database.engine.connect() as connection:

            return connection.execute(
                select(
                    func.coalesce(
                        func.sum(TABLE.c.request_count),
                        0
                    )
                ).where(
                    TABLE.c.scope == request.scope,
                    TABLE.c.subject_hash == subject_hash
                )
            ).scalar_one()

    def assert_same_window(
        self,
        started_at,
        request
    ):

        policy = self.service.get_policy(
            request.scope,
            request.subject
        )

        original_window = (
            self.service.calculate_window(
                started_at,
                policy.window_seconds
            )
        )

        current_window = (
            self.service.calculate_window(
                self.database_time(),
                policy.window_seconds
            )
        )

        self.assertEqual(
            original_window,
            current_window,
            "Test crossed a rate limit window boundary. "
            "Rerun the test suite."
        )

    def cleanup_test_records(self):

        if not self.subjects:

            return

        condition = tuple_(
            TABLE.c.scope,
            TABLE.c.subject_hash
        ).in_(sorted(self.subjects))

        # Remove only counters belonging to this test.

        with self.database.engine.begin() as connection:

            connection.execute(
                delete(TABLE).where(condition)
            )

        # Verify cleanup in an independent connection.

        with self.database.engine.connect() as connection:

            remaining = connection.execute(
                select(func.count())
                .select_from(TABLE)
                .where(condition)
            ).scalar_one()

        self.assertEqual(
            remaining,
            0,
            "Synthetic rate limit records remain."
        )

    # ==========================================
    # 3. SEQUENTIAL LIMIT ENFORCEMENT
    # ==========================================

    def test_sequential_login_limit(self):

        request = self.make_request(
            "login_email",
            self.email
        )

        started = self.database_time()

        results = [
            self.service.reserve([request])
            for _ in range(6)
        ]

        self.assert_same_window(started, request)

        self.assertEqual(
            sum(result.allowed for result in results),
            5
        )

        self.assertFalse(results[-1].allowed)

        self.assertGreater(
            results[-1].retry_after_seconds,
            0
        )

        self.assertEqual(
            self.get_counter(request),
            5
        )

    # ==========================================
    # 4. CONCURRENT LIMIT ENFORCEMENT
    # ==========================================

    def test_concurrent_login_limit(self):

        request = self.make_request(
            "login_email",
            self.email
        )

        total_requests = 12

        barrier = Barrier(total_requests)

        started = self.database_time()

        def worker():

            barrier.wait(timeout=30)

            return self.service.reserve(
                [request]
            )

        with ThreadPoolExecutor(
            max_workers=total_requests
        ) as executor:

            futures = [
                executor.submit(worker)
                for _ in range(total_requests)
            ]

            results = [
                future.result(timeout=60)
                for future in futures
            ]

        self.assert_same_window(started, request)

        allowed = sum(
            result.allowed
            for result in results
        )

        blocked = total_requests - allowed

        self.assertEqual(allowed, 5)

        self.assertEqual(blocked, 7)

        self.assertEqual(
            self.get_counter(request),
            5
        )

        for result in results:

            if not result.allowed:

                self.assertGreater(
                    result.retry_after_seconds,
                    0
                )

        print(
            f"\nConcurrent requests: {total_requests}"
        )

        print(f"Allowed requests: {allowed}")

        print(f"Blocked requests: {blocked}")

        print(
            "Persisted request count:",
            self.get_counter(request)
        )

    # ==========================================
    # 5. MULTI-BUCKET TRANSACTION ROLLBACK
    # ==========================================

    def test_partial_reservation_rollback(self):

        ip_request = self.make_request(
            "login_ip",
            self.ip_address
        )

        email_request = self.make_request(
            "login_email",
            self.email
        )

        started = self.database_time()

        # Exhaust the IP address quota.

        for _ in range(30):

            result = self.service.reserve(
                [ip_request]
            )

            self.assertTrue(result.allowed)

        # Email is processed before IP in the
        # service's sorted lock acquisition order.
        #
        # The email reservation must roll back
        # when the IP reservation is rejected.

        result = self.service.reserve([
            email_request,
            ip_request
        ])

        self.assert_same_window(
            started,
            ip_request
        )

        self.assert_same_window(
            started,
            email_request
        )

        self.assertFalse(result.allowed)

        self.assertEqual(
            self.get_counter(ip_request),
            30
        )

        self.assertEqual(
            self.get_counter(email_request),
            0
        )

    # ==========================================
    # 6. PERSISTENCE ACROSS SERVICE INSTANCES
    # ==========================================

    def test_counter_persistence(self):

        request = self.make_request(
            "login_email",
            self.email
        )

        started = self.database_time()

        for _ in range(3):

            self.assertTrue(
                self.service.reserve(
                    [request]
                ).allowed
            )

        # Recreate the service with the same key.

        reloaded_service = RateLimitService(
            database=self.database,
            secret_key=self.test_key
        )

        results = [
            reloaded_service.reserve([request])
            for _ in range(3)
        ]

        self.assert_same_window(started, request)

        self.assertEqual(
            sum(result.allowed for result in results),
            2
        )

        self.assertFalse(results[-1].allowed)

        self.assertEqual(
            self.get_counter(request),
            5
        )

    # ==========================================
    # 7. NORMALIZED SUBJECT ISOLATION
    # ==========================================

    def test_equivalent_email_shares_quota(self):

        lowercase = self.make_request(
            "login_email",
            self.email
        )

        uppercase = self.make_request(
            "login_email",
            self.email.upper()
        )

        started = self.database_time()

        for _ in range(5):

            result = self.service.reserve(
                [lowercase]
            )

            self.assertTrue(result.allowed)

        result = self.service.reserve(
            [uppercase]
        )

        self.assert_same_window(
            started,
            lowercase
        )

        self.assertFalse(result.allowed)

        self.assertEqual(
            self.get_counter(lowercase),
            5
        )

        self.assertEqual(
            self.get_counter(uppercase),
            5
        )

    # ==========================================
    # 8. DUPLICATE BUCKET PROTECTION
    # ==========================================

    def test_duplicate_buckets_count_once(self):

        first = self.make_request(
            "login_email",
            self.email
        )

        second = self.make_request(
            "login_email",
            self.email.upper()
        )

        result = self.service.reserve([
            first,
            second,
            first
        ])

        self.assertTrue(result.allowed)

        self.assertEqual(
            self.get_counter(first),
            1
        )

    # ==========================================
    # 9. EMAIL AND SMS QUOTA ISOLATION
    # ==========================================

    def test_global_delivery_quota_isolation(self):

        sms_request = self.make_request(
            "otp_send_global",
            "sms"
        )

        email_request = self.make_request(
            "otp_send_global",
            "email"
        )

        started = self.database_time()

        sms_results = [
            self.service.reserve([sms_request])
            for _ in range(21)
        ]

        email_result = self.service.reserve(
            [email_request]
        )

        self.assert_same_window(
            started,
            sms_request
        )

        self.assert_same_window(
            started,
            email_request
        )

        self.assertEqual(
            sum(
                result.allowed
                for result in sms_results
            ),
            20
        )

        self.assertFalse(
            sms_results[-1].allowed
        )

        self.assertTrue(
            email_result.allowed
        )

        self.assertEqual(
            self.get_counter(sms_request),
            20
        )

        self.assertEqual(
            self.get_counter(email_request),
            1
        )


# ==========================================
# 10. RUN AUTOMATED LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print("DOCUFLOW AI - LIVE RATE LIMIT CONCURRENCY TESTS")

    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)

    print("FINAL RATE LIMIT CONCURRENCY SUMMARY")

    print("=" * 65)

    print(
        "Tests Passed:",
        test_run.result.testsRun
    )

    print("Tests Failed: 0")

    print("Database: PostgreSQL")

    print("Concurrent quota enforcement: VERIFIED")

    print("Partial reservation rollback: VERIFIED")

    print("Counter persistence: VERIFIED")

    print("Email and SMS quota isolation: VERIFIED")

    print("Synthetic record cleanup: VERIFIED")

    print("Live Rate Limit Tests: PASSED")

    print("=" * 65)