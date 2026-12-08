# DOCUFLOW AI - OTP CHALLENGE DATABASE MODEL

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
    text
)

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .user_model import User
from .pending_registration_model import PendingRegistration


# ==========================================
# 1. OTP CHALLENGE MODEL
# ==========================================

class OTPChallenge(Base):

    __tablename__ = "otp_challenges"

    __table_args__ = (

        # Support only known delivery channels.

        CheckConstraint(
            "channel IN ('email', 'sms')",
            name="valid_channel"
        ),

        # Support only known verification purposes.

        CheckConstraint(
            "purpose IN ('registration', 'password_reset', 'email_change', 'phone_change')",
            name="valid_purpose"
        ),

        # Registration challenges belong to pending registrations.
        # Recovery and contact changes belong to existing users.
        # Each user-owned purpose has a dedicated channel.

        CheckConstraint(
            "("
            "purpose = 'registration' "
            "AND pending_registration_id IS NOT NULL "
            "AND user_id IS NULL"
            ") OR ("
            "purpose IN ('password_reset', 'email_change') "
            "AND pending_registration_id IS NULL "
            "AND user_id IS NOT NULL "
            "AND channel = 'email'"
            ") OR ("
            "purpose = 'phone_change' "
            "AND pending_registration_id IS NULL "
            "AND user_id IS NOT NULL "
            "AND channel = 'sms'"
            ")",
            name="valid_challenge_owner"
        ),

        # Require normalized destinations.

        CheckConstraint(
            "("
            "channel = 'email' "
            "AND destination = btrim(destination) "
            "AND char_length(destination) > 0 "
            'AND destination = lower(destination COLLATE "C") '
            "AND octet_length(destination) = "
            "char_length(destination)"
            ") OR ("
            "channel = 'sms' "
            "AND destination ~ '^[+][1-9][0-9]{1,14}$'"
            ")",
            name="valid_destination"
        ),

        # Store only protected HMAC-SHA256 digests.

        CheckConstraint(
            "otp_digest ~ '^[0-9a-f]{64}$'",
            name="digest_format"
        ),

        # Never allow more than five incorrect attempts.

        CheckConstraint(
            "max_attempts BETWEEN 1 AND 5",
            name="maximum_attempts"
        ),

        CheckConstraint(
            "failed_attempts >= 0 "
            "AND failed_attempts <= max_attempts",
            name="failed_attempt_bounds"
        ),

        # OTP expiration must follow creation.

        CheckConstraint(
            "expires_at > created_at",
            name="expiration_after_creation"
        ),

        # Maximum configurable OTP lifetime.
        # Default application policy is five minutes.

        CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '600 seconds'",
            name="maximum_lifetime"
        ),

        # Only valid and non-exhausted OTPs may be consumed.

        CheckConstraint(
            "consumed_at IS NULL OR ("
            "consumed_at >= created_at "
            "AND consumed_at < expires_at "
            "AND failed_attempts < max_attempts"
            ")",
            name="valid_consumption"
        ),

        # Invalidation must occur after challenge creation.

        CheckConstraint(
            "invalidated_at IS NULL "
            "OR invalidated_at >= created_at",
            name="valid_invalidation"
        ),

        # A successfully consumed challenge must not
        # also be marked as invalidated.

        CheckConstraint(
            "consumed_at IS NULL "
            "OR invalidated_at IS NULL",
            name="exclusive_terminal_state"
        ),

        # Registration challenge history.

        Index(
            "ix_otp_challenges_registration_id",
            "pending_registration_id"
        ),

        # User-owned challenge history.

        Index(
            "ix_otp_challenges_user_id",
            "user_id"
        ),

        # Destination-level abuse prevention queries.

        Index(
            "ix_otp_challenges_destination_created_at",
            "channel",
            "destination",
            "created_at"
        ),

        # Expired challenge cleanup.

        Index(
            "ix_otp_challenges_expires_at",
            "expires_at"
        ),

        # Allow only one unresolved challenge per
        # registration and verification channel.

        Index(
            "uq_otp_challenges_open_registration",
            "pending_registration_id",
            "channel",
            unique=True,
            postgresql_where=text(
                "pending_registration_id IS NOT NULL "
                "AND consumed_at IS NULL "
                "AND invalidated_at IS NULL"
            )
        ),

        # Allow one unresolved challenge per existing
        # account and verification purpose.

        Index(
            "uq_otp_challenges_open_user_purpose",
            "user_id",
            "purpose",
            unique=True,
            postgresql_where=text(
                "user_id IS NOT NULL "
                "AND consumed_at IS NULL "
                "AND invalidated_at IS NULL"
            )
        ),

    )

    # ======================================
    # 2. CHALLENGE IDENTITY
    # ======================================

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4
    )

    # ======================================
    # 3. CHALLENGE OWNERSHIP
    # ======================================

    pending_registration_id: Mapped[UUID | None] = (
        mapped_column(
            Uuid(as_uuid=True),
            ForeignKey(
                "docuflow.pending_registrations.id",
                ondelete="CASCADE"
            ),
            nullable=True
        )
    )

    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "docuflow.users.id",
            ondelete="CASCADE"
        ),
        nullable=True
    )

    # ======================================
    # 4. VERIFICATION CONTEXT
    # ======================================

    channel: Mapped[str] = mapped_column(
        String(10),
        nullable=False
    )

    purpose: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    destination: Mapped[str] = mapped_column(
        String(254),
        nullable=False
    )

    # ======================================
    # 5. PROTECTED OTP DIGEST
    # ======================================

    otp_digest: Mapped[str] = mapped_column(
        String(64),
        nullable=False
    )

    # ======================================
    # 6. ATTEMPT TRACKING
    # ======================================

    failed_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0")
    )

    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
        server_default=text("5")
    )

    # ======================================
    # 7. CHALLENGE LIFECYCLE
    # ======================================

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )


# ==========================================
# 8. AUTOMATED MODEL TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone

    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable, CreateIndex


    class OTPChallengeModelTests(unittest.TestCase):

        def setUp(self):

            self.table = OTPChallenge.__table__

            self.columns = self.table.columns

            self.constraints = {
                constraint.name: str(constraint.sqltext)
                for constraint in self.table.constraints
                if isinstance(
                    constraint,
                    CheckConstraint
                )
            }

            self.indexes = {
                index.name: index
                for index in self.table.indexes
            }

        def test_table_name_and_schema(self):

            self.assertEqual(
                self.table.name,
                "otp_challenges"
            )

            self.assertEqual(
                self.table.schema,
                "docuflow"
            )

        def test_expected_columns(self):

            self.assertEqual(
                set(self.columns.keys()),
                {
                    "id",
                    "pending_registration_id",
                    "user_id",
                    "channel",
                    "purpose",
                    "destination",
                    "otp_digest",
                    "failed_attempts",
                    "max_attempts",
                    "created_at",
                    "expires_at",
                    "consumed_at",
                    "invalidated_at"
                }
            )

            self.assertNotIn(
                "otp_code",
                self.columns
            )

        def test_uuid_primary_key(self):

            column = self.columns.id

            self.assertTrue(column.primary_key)

            self.assertIsInstance(
                column.type,
                Uuid
            )

            self.assertTrue(column.type.as_uuid)

            self.assertIsNotNone(column.default)

        def test_challenge_foreign_keys(self):

            expected = {
                "pending_registration_id":
                    PendingRegistration.__table__.columns.id,

                "user_id":
                    User.__table__.columns.id
            }

            for field_name, target in expected.items():

                with self.subTest(field=field_name):

                    column = self.columns[field_name]

                    foreign_keys = list(
                        column.foreign_keys
                    )

                    self.assertEqual(
                        len(foreign_keys),
                        1
                    )

                    foreign_key = foreign_keys[0]

                    self.assertIs(
                        foreign_key.column,
                        target
                    )

                    self.assertEqual(
                        foreign_key.ondelete,
                        "CASCADE"
                    )

                    self.assertTrue(column.nullable)

        def test_context_columns(self):

            expected_lengths = {
                "channel": 10,
                "purpose": 20,
                "destination": 254,
                "otp_digest": 64
            }

            for name, length in expected_lengths.items():

                with self.subTest(field=name):

                    column = self.columns[name]

                    self.assertEqual(
                        column.type.length,
                        length
                    )

                    self.assertFalse(column.nullable)

        def test_expected_check_constraints(self):

            expected = {
                "valid_channel",
                "valid_purpose",
                "valid_challenge_owner",
                "valid_destination",
                "digest_format",
                "maximum_attempts",
                "failed_attempt_bounds",
                "expiration_after_creation",
                "maximum_lifetime",
                "valid_consumption",
                "valid_invalidation",
                "exclusive_terminal_state"
            }

            self.assertEqual(
                set(self.constraints),
                {
                    f"ck_otp_challenges_{name}"
                    for name in expected
                }
            )

        def test_channel_and_purpose_constraints(self):

            self.assertIn(
                "('email', 'sms')",
                self.constraints[
                    "ck_otp_challenges_valid_channel"
                ]
            )

            self.assertIn(
                "('registration', 'password_reset', 'email_change', 'phone_change')",
                self.constraints[
                    "ck_otp_challenges_valid_purpose"
                ]
            )

        def test_challenge_ownership_constraint(self):

            constraint = self.constraints[
                "ck_otp_challenges_valid_challenge_owner"
            ]

            for condition in (
                "purpose = 'registration'",
                "purpose IN ('password_reset', 'email_change')",
                "purpose = 'phone_change'",
                "channel = 'sms'",
                "pending_registration_id IS NOT NULL",
                "pending_registration_id IS NULL",
                "user_id IS NOT NULL",
                "user_id IS NULL",
                "channel = 'email'"
            ):

                self.assertIn(
                    condition,
                    constraint
                )

        def test_destination_constraint(self):

            constraint = self.constraints[
                "ck_otp_challenges_valid_destination"
            ]

            self.assertIn(
                'lower(destination COLLATE "C")',
                constraint
            )

            self.assertIn(
                "^[+][1-9][0-9]{1,14}$",
                constraint
            )

        def test_digest_protection(self):

            self.assertIn(
                "^[0-9a-f]{64}$",
                self.constraints[
                    "ck_otp_challenges_digest_format"
                ]
            )

            self.assertEqual(
                self.columns.otp_digest.type.length,
                64
            )

        def test_attempt_defaults(self):

            failed = self.columns.failed_attempts

            maximum = self.columns.max_attempts

            self.assertIsInstance(
                failed.type,
                Integer
            )

            self.assertIsInstance(
                maximum.type,
                Integer
            )

            self.assertEqual(failed.default.arg, 0)

            self.assertEqual(maximum.default.arg, 5)

            self.assertEqual(
                str(failed.server_default.arg),
                "0"
            )

            self.assertEqual(
                str(maximum.server_default.arg),
                "5"
            )

        def test_attempt_limit_constraints(self):

            self.assertIn(
                "max_attempts BETWEEN 1 AND 5",
                self.constraints[
                    "ck_otp_challenges_maximum_attempts"
                ]
            )

            constraint = self.constraints[
                "ck_otp_challenges_failed_attempt_bounds"
            ]

            self.assertIn(
                "failed_attempts >= 0",
                constraint
            )

            self.assertIn(
                "failed_attempts <= max_attempts",
                constraint
            )

        def test_expiration_constraints(self):

            self.assertIn(
                "expires_at > created_at",
                self.constraints[
                    "ck_otp_challenges_expiration_after_creation"
                ]
            )

            self.assertIn(
                "INTERVAL '600 seconds'",
                self.constraints[
                    "ck_otp_challenges_maximum_lifetime"
                ]
            )

        def test_consumption_constraints(self):

            constraint = self.constraints[
                "ck_otp_challenges_valid_consumption"
            ]

            for condition in (
                "consumed_at IS NULL",
                "consumed_at >= created_at",
                "consumed_at < expires_at",
                "failed_attempts < max_attempts"
            ):

                self.assertIn(
                    condition,
                    constraint
                )

        def test_invalidation_constraints(self):

            self.assertIn(
                "invalidated_at >= created_at",
                self.constraints[
                    "ck_otp_challenges_valid_invalidation"
                ]
            )

            self.assertEqual(
                self.constraints[
                    "ck_otp_challenges_exclusive_terminal_state"
                ],
                "consumed_at IS NULL "
                "OR invalidated_at IS NULL"
            )

        def test_timezone_aware_timestamps(self):

            optional = {
                "consumed_at",
                "invalidated_at"
            }

            for name in (
                "created_at",
                "expires_at",
                "consumed_at",
                "invalidated_at"
            ):

                with self.subTest(field=name):

                    column = self.columns[name]

                    self.assertIsInstance(
                        column.type,
                        DateTime
                    )

                    self.assertTrue(column.type.timezone)

                    self.assertEqual(
                        column.nullable,
                        name in optional
                    )

        def test_expected_indexes(self):

            expected = {
                "ix_otp_challenges_registration_id":
                    ("pending_registration_id",),

                "ix_otp_challenges_user_id":
                    ("user_id",),

                "ix_otp_challenges_destination_created_at":
                    ("channel", "destination", "created_at"),

                "ix_otp_challenges_expires_at":
                    ("expires_at",),

                "uq_otp_challenges_open_registration":
                    ("pending_registration_id", "channel"),

                "uq_otp_challenges_open_user_purpose":
                    ("user_id", "purpose")
            }

            actual = {
                name: tuple(index.columns.keys())
                for name, index in self.indexes.items()
            }

            self.assertEqual(actual, expected)

        def test_single_unresolved_registration_challenge(self):

            index = self.indexes[
                "uq_otp_challenges_open_registration"
            ]

            self.assertTrue(index.unique)

            ddl = str(
                CreateIndex(index).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE UNIQUE INDEX",
                ddl
            )

            self.assertIn(
                "pending_registration_id IS NOT NULL",
                ddl
            )

            self.assertIn(
                "consumed_at IS NULL",
                ddl
            )

            self.assertIn(
                "invalidated_at IS NULL",
                ddl
            )

        def test_single_unresolved_user_purpose_challenge(self):

            index = self.indexes[
                "uq_otp_challenges_open_user_purpose"
            ]

            self.assertTrue(index.unique)

            ddl = str(
                CreateIndex(index).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE UNIQUE INDEX",
                ddl
            )

            self.assertIn(
                "user_id IS NOT NULL",
                ddl
            )

            self.assertIn(
                "consumed_at IS NULL",
                ddl
            )

            self.assertIn(
                "invalidated_at IS NULL",
                ddl
            )

        def test_registration_challenge_object(self):

            now = datetime.now(timezone.utc)

            registration_id = uuid4()

            challenge = OTPChallenge(
                pending_registration_id=registration_id,
                channel="email",
                purpose="registration",
                destination="customer@example.com",
                otp_digest="a" * 64,
                failed_attempts=0,
                max_attempts=5,
                created_at=now,
                expires_at=now + timedelta(minutes=5)
            )

            self.assertEqual(
                challenge.pending_registration_id,
                registration_id
            )

            self.assertIsNone(challenge.user_id)

            self.assertIsNone(challenge.consumed_at)

            self.assertIsNone(challenge.invalidated_at)

            self.assertEqual(
                challenge.expires_at - challenge.created_at,
                timedelta(minutes=5)
            )

        def test_password_recovery_challenge_object(self):

            now = datetime.now(timezone.utc)

            user_id = uuid4()

            challenge = OTPChallenge(
                user_id=user_id,
                channel="email",
                purpose="password_reset",
                destination="customer@example.com",
                otp_digest="b" * 64,
                failed_attempts=0,
                max_attempts=5,
                created_at=now,
                expires_at=now + timedelta(minutes=5)
            )

            self.assertEqual(
                challenge.user_id,
                user_id
            )

            self.assertIsNone(
                challenge.pending_registration_id
            )

            self.assertEqual(
                challenge.purpose,
                "password_reset"
            )

        def test_postgresql_table_definition(self):

            ddl = str(
                CreateTable(self.table).compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn(
                "CREATE TABLE docuflow.otp_challenges",
                ddl
            )

            self.assertIn(
                "PRIMARY KEY (id)",
                ddl
            )

            self.assertIn(
                "REFERENCES docuflow.users (id)",
                ddl
            )

            self.assertIn(
                "REFERENCES docuflow.pending_registrations (id)",
                ddl
            )

            self.assertIn(
                "ON DELETE CASCADE",
                ddl
            )

            self.assertIn(
                "TIMESTAMP WITH TIME ZONE",
                ddl
            )

            for name in self.constraints:

                self.assertIn(name, ddl)


        def test_contact_change_ownership_matrix(self):

            import sqlite3

            expression = self.constraints[
                "ck_otp_challenges_valid_challenge_owner"
            ]

            with sqlite3.connect(":memory:") as connection:

                for purpose in (
                    "registration", "password_reset",
                    "email_change", "phone_change", "unsupported"
                ):

                    for channel in ("email", "sms"):

                        for pending in (None, "registration-id"):

                            for user in (None, "user-id"):

                                expected = (
                                    purpose == "registration"
                                    and pending is not None
                                    and user is None
                                ) or (
                                    pending is None
                                    and user is not None
                                    and (
                                        (purpose in (
                                            "password_reset", "email_change"
                                        ) and channel == "email")
                                        or (purpose == "phone_change"
                                            and channel == "sms")
                                    )
                                )

                                actual = connection.execute(
                                    f"SELECT ({expression}) FROM ("
                                    "SELECT ? AS purpose, ? AS channel, "
                                    "? AS pending_registration_id, ? AS user_id)",
                                    (purpose, channel, pending, user)
                                ).fetchone()[0]

                                with self.subTest(
                                    purpose=purpose, channel=channel,
                                    pending=pending, user=user
                                ):
                                    self.assertEqual(actual, int(expected))

        def test_user_purpose_index_is_composite(self):

            index = self.indexes[
                "uq_otp_challenges_open_user_purpose"
            ]
            self.assertEqual(
                tuple(index.columns.keys()), ("user_id", "purpose")
            )
            self.assertTrue(index.unique)

        def test_contact_change_challenge_objects(self):

            now = datetime.now(timezone.utc)
            user_id = uuid4()

            for purpose, channel, destination in (
                ("email_change", "email", "replacement@example.com"),
                ("phone_change", "sms", "+918765432109")
            ):
                with self.subTest(purpose=purpose):
                    challenge = OTPChallenge(
                        user_id=user_id,
                        purpose=purpose,
                        channel=channel,
                        destination=destination,
                        otp_digest="a" * 64,
                        failed_attempts=0,
                        max_attempts=5,
                        created_at=now,
                        expires_at=now + timedelta(minutes=5)
                    )
                    self.assertEqual(challenge.user_id, user_id)
                    self.assertIsNone(challenge.pending_registration_id)
                    self.assertEqual(challenge.purpose, purpose)
                    self.assertEqual(challenge.channel, channel)
                    self.assertEqual(challenge.destination, destination)

    unittest.main(verbosity=2)