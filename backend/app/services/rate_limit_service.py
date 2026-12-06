# DOCUFLOW AI - ATOMIC RATE LIMITING SERVICE

import hashlib
import hmac
import ipaddress
import json
import math

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, text
from sqlalchemy.dialects.postgresql import insert

from backend.app.db.auth_rate_limit_model import (
    AuthRateLimit,
    RATE_LIMIT_SCOPES
)

from .database_connection import DatabaseConnection

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .phone_service import (
    normalize_phone_number,
    PhoneValidationError
)


# ==========================================
# 1. RATE LIMIT CONFIGURATION
# ==========================================

RATE_LIMIT_KEY_LENGTH = 32

RATE_LIMIT_CONTEXT = "docuflow-rate-limit-v1"

MAX_REQUEST_BUCKETS = 12


@dataclass(frozen=True)
class RateLimitPolicy:

    maximum_requests: int
    window_seconds: int


POLICIES = {

    "registration_ip":
        RateLimitPolicy(10, 3600),

    "registration_email":
        RateLimitPolicy(5, 3600),

    "registration_phone":
        RateLimitPolicy(5, 3600),

    "otp_send_ip":
        RateLimitPolicy(20, 3600),

    "otp_send_destination":
        RateLimitPolicy(5, 3600),

    "otp_send_global":
        RateLimitPolicy(100, 86400),

    "otp_verify_ip":
        RateLimitPolicy(30, 1800),

    "otp_verify_destination":
        RateLimitPolicy(10, 1800),

    "login_ip":
        RateLimitPolicy(30, 900),

    "login_email":
        RateLimitPolicy(5, 900),

    "password_reset_ip":
        RateLimitPolicy(10, 3600),

    "password_reset_email":
        RateLimitPolicy(3, 3600)
}


GLOBAL_SMS_POLICY = RateLimitPolicy(
    maximum_requests=20,
    window_seconds=86400
)


# ==========================================
# 2. REQUEST AND RESPONSE STRUCTURES
# ==========================================

@dataclass(frozen=True)
class RateLimitRequest:

    scope: str
    subject: str


@dataclass(frozen=True)
class RateLimitDecision:

    allowed: bool
    retry_after_seconds: int = 0


# ==========================================
# 3. CUSTOM EXCEPTIONS
# ==========================================

class RateLimitConfigurationError(ValueError):
    """Raised when rate limit configuration is invalid."""


class RateLimitValidationError(ValueError):
    """Raised when a rate limit request is invalid."""


class _QuotaExceeded(Exception):
    """Internal exception used to roll back a reservation."""

    def __init__(self, retry_after_seconds: int):

        super().__init__("Rate limit exceeded.")

        self.retry_after_seconds = retry_after_seconds


# ==========================================
# 4. RATE LIMIT SERVICE
# ==========================================

class RateLimitService:

    def __init__(
        self,
        database: DatabaseConnection,
        secret_key: bytes
    ):

        if (
            type(secret_key) is not bytes
            or len(secret_key) != RATE_LIMIT_KEY_LENGTH
        ):

            raise RateLimitConfigurationError(
                "Invalid rate limit security key."
            )

        self._database = database
        self._secret_key = secret_key

    # ======================================
    # 5. SUBJECT NORMALIZATION
    # ======================================

    @staticmethod
    def normalize_subject(
        scope: str,
        subject: str
    ) -> str:

        if (
            not isinstance(scope, str)
            or scope not in POLICIES
        ):

            raise RateLimitValidationError(
                "Unsupported rate limit scope."
            )

        if (
            not isinstance(subject, str)
            or not subject
            or len(subject) > 1024
        ):

            raise RateLimitValidationError(
                "Invalid rate limit subject."
            )

        try:

            # Normalize IP addresses.

            if scope.endswith("_ip"):

                if "%" in subject:

                    raise ValueError(
                        "Scoped IP addresses are unsupported."
                    )

                address = ipaddress.ip_address(subject)

                # Treat IPv4-mapped IPv6 addresses
                # as their equivalent IPv4 identity.

                if isinstance(
                    address,
                    ipaddress.IPv6Address
                ):

                    if address.ipv4_mapped is not None:

                        address = address.ipv4_mapped

                return address.compressed

            # Normalize email addresses.

            if scope.endswith("_email"):

                return normalize_email(subject)

            # Normalize mobile numbers.

            if scope.endswith("_phone"):

                return normalize_phone_number(subject)

            # OTP destination can be email or SMS.

            if scope.endswith("_destination"):

                if subject.startswith("+"):

                    return (
                        "sms:"
                        + normalize_phone_number(subject)
                    )

                return (
                    "email:"
                    + normalize_email(subject)
                )

            # Separate global email and SMS quotas.

            if scope == "otp_send_global":

                if subject not in ("email", "sms"):

                    raise ValueError(
                        "Unsupported delivery channel."
                    )

                return subject

        except (
            ValueError,
            EmailValidationError,
            PhoneValidationError
        ):

            raise RateLimitValidationError(
                "Invalid rate limit subject."
            ) from None

        raise RateLimitValidationError(
            "Unsupported rate limit scope."
        )

    # ======================================
    # 6. PROTECTED SUBJECT HASHING
    # ======================================

    def hash_subject(
        self,
        scope: str,
        subject: str
    ) -> str:

        normalized = self.normalize_subject(
            scope,
            subject
        )

        payload = json.dumps(
            [
                RATE_LIMIT_CONTEXT,
                scope,
                normalized
            ],
            ensure_ascii=True,
            separators=(",", ":")
        ).encode("utf-8")

        return hmac.new(
            self._secret_key,
            payload,
            hashlib.sha256
        ).hexdigest()

    # ======================================
    # 7. RATE LIMIT POLICY SELECTION
    # ======================================

    @staticmethod
    def get_policy(
        scope: str,
        subject: str
    ) -> RateLimitPolicy:

        normalized = RateLimitService.normalize_subject(
            scope,
            subject
        )

        if (
            scope == "otp_send_global"
            and normalized == "sms"
        ):

            return GLOBAL_SMS_POLICY

        return POLICIES[scope]

    # ======================================
    # 8. CALCULATE FIXED TIME WINDOW
    # ======================================

    @staticmethod
    def calculate_window(
        now: datetime,
        window_seconds: int
    ) -> tuple[datetime, datetime]:

        if (
            not isinstance(now, datetime)
            or now.utcoffset() is None
        ):

            raise RateLimitValidationError(
                "Timezone-aware timestamp required."
            )

        if (
            type(window_seconds) is not int
            or not 1 <= window_seconds <= 86400
        ):

            raise RateLimitValidationError(
                "Invalid rate limit window."
            )

        timestamp = math.floor(now.timestamp())

        window_timestamp = (
            timestamp // window_seconds
        ) * window_seconds

        window_start = datetime.fromtimestamp(
            window_timestamp,
            tz=timezone.utc
        )

        expires_at = window_start + timedelta(
            seconds=window_seconds
        )

        return window_start, expires_at

    # ======================================
    # 9. BUILD ATOMIC COUNTER STATEMENT
    # ======================================

    @staticmethod
    def build_counter_statement(
        scope: str,
        subject_hash: str,
        window_start: datetime,
        expires_at: datetime,
        maximum_requests: int
    ):

        table = AuthRateLimit.__table__

        statement = insert(table).values(
            scope=scope,
            subject_hash=subject_hash,
            window_start=window_start,
            expires_at=expires_at,
            request_count=1
        )

        # PostgreSQL handles concurrent updates
        # to the same counter atomically.

        statement = statement.on_conflict_do_update(

            index_elements=[
                table.c.scope,
                table.c.subject_hash,
                table.c.window_start
            ],

            set_={
                "request_count":
                    table.c.request_count + 1
            },

            where=and_(
                table.c.request_count < maximum_requests,
                table.c.expires_at == expires_at
            )
        )

        return statement.returning(
            table.c.request_count
        )

    # ======================================
    # 10. RESERVE ONE COUNTER
    # ======================================

    def _reserve_one(
        self,
        connection,
        scope,
        subject_hash,
        window_start,
        expires_at,
        maximum_requests
    ):

        statement = self.build_counter_statement(
            scope=scope,
            subject_hash=subject_hash,
            window_start=window_start,
            expires_at=expires_at,
            maximum_requests=maximum_requests
        )

        return connection.execute(
            statement
        ).scalar_one_or_none()

    # ======================================
    # 11. RESERVE MULTIPLE RATE LIMITS
    # ======================================

    def reserve(
        self,
        requests: list[RateLimitRequest]
    ) -> RateLimitDecision:

        if (
            not isinstance(requests, (list, tuple))
            or not requests
            or len(requests) > MAX_REQUEST_BUCKETS
        ):

            raise RateLimitValidationError(
                "Invalid rate limit request collection."
            )

        prepared = {}

        # Validate every request before opening
        # a database transaction.

        for request in requests:

            if not isinstance(
                request,
                RateLimitRequest
            ):

                raise RateLimitValidationError(
                    "Invalid rate limit request."
                )

            policy = self.get_policy(
                request.scope,
                request.subject
            )

            subject_hash = self.hash_subject(
                request.scope,
                request.subject
            )

            # Deduplicate equivalent rate-limit buckets.

            prepared[
                (request.scope, subject_hash)
            ] = policy

        try:

            # Own the transaction independently of the
            # subsequent authentication operation.
            #
            # Successful reservations are committed even
            # if the password or OTP is later rejected.

            with self._database.engine.begin() as connection:

                now = connection.execute(
                    text("SELECT clock_timestamp()")
                ).scalar_one()

                # Consistent lock acquisition order reduces
                # deadlock risk between concurrent requests.

                for scope, subject_hash in sorted(prepared):

                    policy = prepared[
                        (scope, subject_hash)
                    ]

                    window_start, expires_at = (
                        self.calculate_window(
                            now,
                            policy.window_seconds
                        )
                    )

                    count = self._reserve_one(
                        connection=connection,
                        scope=scope,
                        subject_hash=subject_hash,
                        window_start=window_start,
                        expires_at=expires_at,
                        maximum_requests=(
                            policy.maximum_requests
                        )
                    )

                    if count is None:

                        retry_after = max(
                            1,
                            math.ceil(
                                (expires_at - now).total_seconds()
                            )
                        )

                        # Raising inside the transaction
                        # rolls back every partial reservation.

                        raise _QuotaExceeded(
                            retry_after
                        )

            return RateLimitDecision(
                allowed=True
            )

        except _QuotaExceeded as exc:

            return RateLimitDecision(
                allowed=False,
                retry_after_seconds=(
                    exc.retry_after_seconds
                )
            )


# ==========================================
# 12. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import secrets
    import unittest

    from unittest.mock import MagicMock, patch

    from sqlalchemy.dialects import postgresql


    class RateLimitServiceTests(unittest.TestCase):

        def setUp(self):

            self.database = MagicMock()

            self.service = RateLimitService(
                database=self.database,
                secret_key=secrets.token_bytes(32)
            )

            self.now = datetime(
                2026, 12, 6,
                12, 7, 42,
                tzinfo=timezone.utc
            )

            self.transaction = (
                self.database.engine.begin.return_value
            )

            self.transaction.__exit__.return_value = False

            self.connection = (
                self.transaction.__enter__.return_value
            )

            self.connection.execute.return_value.scalar_one.return_value = (
                self.now
            )

        def test_all_policy_scopes_supported(self):

            self.assertEqual(
                set(POLICIES),
                set(RATE_LIMIT_SCOPES)
            )

            self.assertEqual(len(POLICIES), 12)

        def test_global_delivery_quotas(self):

            email = self.service.get_policy(
                "otp_send_global",
                "email"
            )

            sms = self.service.get_policy(
                "otp_send_global",
                "sms"
            )

            self.assertEqual(
                email.maximum_requests,
                100
            )

            self.assertEqual(
                sms.maximum_requests,
                20
            )

            self.assertEqual(
                sms.window_seconds,
                86400
            )

        def test_email_normalization(self):

            first = self.service.hash_subject(
                "login_email",
                "CUSTOMER@EXAMPLE.COM"
            )

            second = self.service.hash_subject(
                "login_email",
                "customer@example.com"
            )

            self.assertEqual(first, second)
            self.assertEqual(len(first), 64)

        def test_phone_normalization(self):

            first = self.service.hash_subject(
                "otp_send_destination",
                "+91 81234 56789"
            )

            second = self.service.hash_subject(
                "otp_send_destination",
                "+918123456789"
            )

            self.assertEqual(first, second)

        def test_ip_normalization(self):

            first = self.service.hash_subject(
                "login_ip",
                "192.0.2.10"
            )

            second = self.service.hash_subject(
                "login_ip",
                "::ffff:192.0.2.10"
            )

            self.assertEqual(first, second)

            self.assertEqual(
                self.service.normalize_subject(
                    "login_ip",
                    "2001:0db8:0000:0000::1"
                ),
                "2001:db8::1"
            )

        def test_scope_isolation(self):

            first = self.service.hash_subject(
                "login_email",
                "customer@example.com"
            )

            second = self.service.hash_subject(
                "registration_email",
                "customer@example.com"
            )

            self.assertNotEqual(first, second)

        def test_invalid_secret_rejected(self):

            for key in (
                None,
                "",
                b"",
                b"a" * 31,
                b"a" * 33
            ):

                with self.assertRaises(
                    RateLimitConfigurationError
                ):

                    RateLimitService(
                        self.database,
                        key
                    )

        def test_invalid_requests_rejected(self):

            invalid_requests = (
                [],
                ["invalid"],
                [
                    RateLimitRequest(
                        "unsupported",
                        "example"
                    )
                ],
                [
                    RateLimitRequest(
                        "login_ip",
                        "invalid"
                    )
                ],
                [
                    RateLimitRequest(
                        "otp_send_global",
                        "fax"
                    )
                ]
            )

            for requests in invalid_requests:

                with self.assertRaises(
                    RateLimitValidationError
                ):

                    self.service.reserve(requests)

            self.database.engine.begin.assert_not_called()

        def test_fixed_window_calculation(self):

            start, end = (
                self.service.calculate_window(
                    self.now,
                    900
                )
            )

            self.assertEqual(start.minute, 0)
            self.assertEqual(start.second, 0)

            self.assertEqual(
                end - start,
                timedelta(minutes=15)
            )

            self.assertEqual(end.minute, 15)

        def test_atomic_statement_definition(self):

            start, end = (
                self.service.calculate_window(
                    self.now,
                    900
                )
            )

            statement = (
                self.service.build_counter_statement(
                    scope="login_email",
                    subject_hash="a" * 64,
                    window_start=start,
                    expires_at=end,
                    maximum_requests=5
                )
            )

            sql = str(
                statement.compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "ON CONFLICT "
                "(scope, subject_hash, window_start) "
                "DO UPDATE",
                sql
            )

            self.assertIn("WHERE", sql)
            self.assertIn("RETURNING", sql)

        def test_successful_reservation(self):

            with patch.object(
                self.service,
                "_reserve_one",
                return_value=1
            ) as reserve_one:

                result = self.service.reserve([
                    RateLimitRequest(
                        "login_ip",
                        "192.0.2.10"
                    ),
                    RateLimitRequest(
                        "login_email",
                        "customer@example.com"
                    )
                ])

                self.assertTrue(result.allowed)

                self.assertEqual(
                    result.retry_after_seconds,
                    0
                )

                self.assertEqual(
                    reserve_one.call_count,
                    2
                )

                scopes = [
                    call.kwargs["scope"]
                    for call in reserve_one.call_args_list
                ]

                self.assertEqual(
                    scopes,
                    sorted(scopes)
                )

                self.transaction.__exit__.assert_called_once_with(
                    None, None, None
                )

        def test_exceeded_quota_rolls_back(self):

            with patch.object(
                self.service,
                "_reserve_one",
                side_effect=[1, None]
            ):

                result = self.service.reserve([
                    RateLimitRequest(
                        "login_ip",
                        "192.0.2.10"
                    ),
                    RateLimitRequest(
                        "login_email",
                        "customer@example.com"
                    )
                ])

                self.assertFalse(result.allowed)

                self.assertEqual(
                    result.retry_after_seconds,
                    438
                )

                exception_type = (
                    self.transaction.__exit__.call_args.args[0]
                )

                self.assertIs(
                    exception_type,
                    _QuotaExceeded
                )

        def test_duplicate_buckets_counted_once(self):

            with patch.object(
                self.service,
                "_reserve_one",
                return_value=1
            ) as reserve_one:

                result = self.service.reserve([
                    RateLimitRequest(
                        "login_email",
                        "CUSTOMER@EXAMPLE.COM"
                    ),
                    RateLimitRequest(
                        "login_email",
                        "customer@example.com"
                    )
                ])

                self.assertTrue(result.allowed)

                reserve_one.assert_called_once()


    unittest.main(verbosity=2)