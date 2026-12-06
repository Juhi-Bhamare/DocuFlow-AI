# DOCUFLOW AI - PERSISTENT AUTH RATE LIMIT MODEL

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    text
)

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# ==========================================
# 1. RATE LIMIT SCOPES
# ==========================================

RATE_LIMIT_SCOPES = (
    "registration_ip",
    "registration_email",
    "registration_phone",
    "otp_send_ip",
    "otp_send_destination",
    "otp_send_global",
    "otp_verify_ip",
    "otp_verify_destination",
    "login_ip",
    "login_email",
    "password_reset_ip",
    "password_reset_email"
)


# ==========================================
# 2. AUTHENTICATION RATE LIMIT MODEL
# ==========================================

class AuthRateLimit(Base):

    __tablename__ = "auth_rate_limits"

    __table_args__ = (

        # Accept only supported rate-limit scopes.

        CheckConstraint(
            "scope IN (" +
            ", ".join(
                f"'{scope}'"
                for scope in RATE_LIMIT_SCOPES
            ) +
            ")",
            name="valid_scope"
        ),

        # Store protected subject identifiers
        # instead of raw email addresses,
        # phone numbers or IP addresses.

        CheckConstraint(
            "subject_hash ~ '^[0-9a-f]{64}$'",
            name="subject_hash_format"
        ),

        # A created counter represents at least
        # one accepted request.

        CheckConstraint(
            "request_count >= 1",
            name="positive_request_count"
        ),

        # Each rate-limit window must have
        # a valid expiration timestamp.

        CheckConstraint(
            "expires_at > window_start",
            name="valid_window"
        ),

        # Restrict individual windows to
        # a maximum duration of 24 hours.

        CheckConstraint(
            "expires_at <= window_start + "
            "INTERVAL '24 hours'",
            name="maximum_window_duration"
        ),

        # Efficient cleanup of expired counters.

        Index(
            "ix_auth_rate_limits_expires_at",
            "expires_at"
        ),

    )

    # ======================================
    # 3. RATE LIMIT SCOPE
    # ======================================

    scope: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        nullable=False
    )

    # ======================================
    # 4. PROTECTED SUBJECT IDENTIFIER
    # ======================================

    subject_hash: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        nullable=False
    )

    # ======================================
    # 5. TIME WINDOW
    # ======================================

    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        primary_key=True,
        nullable=False
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    # ======================================
    # 6. REQUEST COUNTER
    # ======================================

    request_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1")
    )


# ==========================================
# 7. AUTOMATED MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable, CreateIndex


    class AuthRateLimitModelTests(unittest.TestCase):

        def setUp(self):

            self.table = AuthRateLimit.__table__

            self.columns = self.table.columns

            self.constraints = {
                constraint.name: str(constraint.sqltext)
                for constraint in self.table.constraints
                if isinstance(
                    constraint,
                    CheckConstraint
                )
            }

        def test_table_name_and_schema(self):

            self.assertEqual(
                self.table.name,
                "auth_rate_limits"
            )

            self.assertEqual(
                self.table.schema,
                "docuflow"
            )

        def test_expected_columns(self):

            self.assertEqual(
                set(self.columns.keys()),
                {
                    "scope",
                    "subject_hash",
                    "window_start",
                    "expires_at",
                    "request_count"
                }
            )

        def test_composite_primary_key(self):

            self.assertEqual(
                tuple(
                    self.table.primary_key.columns.keys()
                ),
                (
                    "scope",
                    "subject_hash",
                    "window_start"
                )
            )

        def test_supported_rate_limit_scopes(self):

            self.assertEqual(
                len(RATE_LIMIT_SCOPES),
                12
            )

            self.assertEqual(
                len(set(RATE_LIMIT_SCOPES)),
                12
            )

            constraint = self.constraints[
                "ck_auth_rate_limits_valid_scope"
            ]

            for scope in RATE_LIMIT_SCOPES:

                with self.subTest(scope=scope):

                    self.assertIn(
                        f"'{scope}'",
                        constraint
                    )

        def test_protected_subject_identifier(self):

            column = self.columns.subject_hash

            self.assertEqual(
                column.type.length,
                64
            )

            self.assertFalse(column.nullable)

            self.assertIn(
                "^[0-9a-f]{64}$",
                self.constraints[
                    "ck_auth_rate_limits_subject_hash_format"
                ]
            )

            for field_name in (
                "email",
                "phone_number",
                "ip_address"
            ):

                self.assertNotIn(
                    field_name,
                    self.columns
                )

        def test_request_counter_defaults(self):

            column = self.columns.request_count

            self.assertIsInstance(
                column.type,
                Integer
            )

            self.assertFalse(column.nullable)

            self.assertEqual(
                column.default.arg,
                1
            )

            self.assertEqual(
                str(column.server_default.arg),
                "1"
            )

            self.assertIn(
                "request_count >= 1",
                self.constraints[
                    "ck_auth_rate_limits_positive_request_count"
                ]
            )

        def test_timezone_aware_window(self):

            for name in (
                "window_start",
                "expires_at"
            ):

                with self.subTest(field=name):

                    column = self.columns[name]

                    self.assertIsInstance(
                        column.type,
                        DateTime
                    )

                    self.assertTrue(
                        column.type.timezone
                    )

                    self.assertFalse(
                        column.nullable
                    )

        def test_window_security_constraints(self):

            self.assertIn(
                "expires_at > window_start",
                self.constraints[
                    "ck_auth_rate_limits_valid_window"
                ]
            )

            self.assertIn(
                "INTERVAL '24 hours'",
                self.constraints[
                    "ck_auth_rate_limits_maximum_window_duration"
                ]
            )

        def test_expected_check_constraints(self):

            expected = {
                "valid_scope",
                "subject_hash_format",
                "positive_request_count",
                "valid_window",
                "maximum_window_duration"
            }

            self.assertEqual(
                set(self.constraints),
                {
                    f"ck_auth_rate_limits_{name}"
                    for name in expected
                }
            )

        def test_expiration_cleanup_index(self):

            indexes = {
                index.name: index
                for index in self.table.indexes
            }

            self.assertEqual(
                set(indexes),
                {
                    "ix_auth_rate_limits_expires_at"
                }
            )

            index = indexes[
                "ix_auth_rate_limits_expires_at"
            ]

            self.assertEqual(
                tuple(index.columns.keys()),
                ("expires_at",)
            )

            ddl = str(
                CreateIndex(index).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE INDEX",
                ddl
            )

        def test_rate_limit_object_creation(self):

            now = datetime.now(timezone.utc)

            record = AuthRateLimit(
                scope="login_email",
                subject_hash="a" * 64,
                window_start=now,
                expires_at=(
                    now + timedelta(minutes=15)
                ),
                request_count=1
            )

            self.assertEqual(
                record.scope,
                "login_email"
            )

            self.assertEqual(
                record.request_count,
                1
            )

            self.assertEqual(
                record.expires_at - record.window_start,
                timedelta(minutes=15)
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.auth_rate_limits",
                ddl
            )

            self.assertIn(
                "PRIMARY KEY (scope, subject_hash, window_start)",
                ddl
            )

            self.assertIn(
                "TIMESTAMP WITH TIME ZONE",
                ddl
            )

            self.assertIn(
                "INTEGER DEFAULT 1 NOT NULL",
                ddl
            )

            for name in self.constraints:

                self.assertIn(name, ddl)


    unittest.main(verbosity=2)