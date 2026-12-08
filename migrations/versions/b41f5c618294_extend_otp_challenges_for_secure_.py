"""extend otp challenges for secure contact changes

Revision ID: b41f5c618294
Revises: 77b5c50b4b75
Create Date: 2026-12-09 04:50:49.193923

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# ==========================================
# 1. MIGRATION IDENTIFIERS
# ==========================================

revision: str = "b41f5c618294"

down_revision: Union[str, Sequence[str], None] = (
    "77b5c50b4b75"
)

branch_labels: Union[str, Sequence[str], None] = None

depends_on: Union[str, Sequence[str], None] = None


# ==========================================
# 2. MIGRATION CONFIGURATION
# ==========================================

SCHEMA = "docuflow"

TABLE = "otp_challenges"

PURPOSE_CONSTRAINT = (
    "ck_otp_challenges_valid_purpose"
)

OWNER_CONSTRAINT = (
    "ck_otp_challenges_valid_challenge_owner"
)

LEGACY_INDEX = (
    "uq_otp_challenges_open_recovery"
)

CONTACT_INDEX = (
    "uq_otp_challenges_open_user_purpose"
)


# ==========================================
# 3. ORIGINAL DATABASE CONSTRAINTS
# ==========================================

LEGACY_PURPOSE_CHECK = (
    "purpose IN ('registration', 'password_reset')"
)

LEGACY_OWNER_CHECK = (
    "("
    "purpose = 'registration' "
    "AND pending_registration_id IS NOT NULL "
    "AND user_id IS NULL"
    ") OR ("
    "purpose = 'password_reset' "
    "AND pending_registration_id IS NULL "
    "AND user_id IS NOT NULL "
    "AND channel = 'email'"
    ")"
)


# ==========================================
# 4. UPDATED DATABASE CONSTRAINTS
# ==========================================

CONTACT_PURPOSE_CHECK = (
    "purpose IN ("
    "'registration', "
    "'password_reset', "
    "'email_change', "
    "'phone_change'"
    ")"
)

CONTACT_OWNER_CHECK = (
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
    ")"
)

OPEN_USER_CHALLENGE = (
    "user_id IS NOT NULL "
    "AND consumed_at IS NULL "
    "AND invalidated_at IS NULL"
)


# ==========================================
# 5. DATABASE UPGRADE
# ==========================================

def upgrade() -> None:
    """Enable secure email and phone change challenges."""

    # Bound lock acquisition and statement execution.
    # Failed operations roll back transactionally.

    op.execute(
        sa.text("SET LOCAL lock_timeout = '5s'")
    )

    op.execute(
        sa.text("SET LOCAL statement_timeout = '60s'")
    )

    # Prevent concurrent challenge modifications while
    # replacing constraints and uniqueness enforcement.

    op.execute(
        sa.text(
            "LOCK TABLE docuflow.otp_challenges "
            "IN ACCESS EXCLUSIVE MODE"
        )
    )

    # Remove the original verification restrictions.

    op.drop_constraint(
        op.f(OWNER_CONSTRAINT),
        TABLE,
        schema=SCHEMA,
        type_="check"
    )

    op.drop_constraint(
        op.f(PURPOSE_CONSTRAINT),
        TABLE,
        schema=SCHEMA,
        type_="check"
    )

    # Install the expanded verification purposes.

    op.create_check_constraint(
        op.f(PURPOSE_CONSTRAINT),
        TABLE,
        CONTACT_PURPOSE_CHECK,
        schema=SCHEMA
    )

    # Enforce the correct owner and delivery channel
    # for each verification purpose.

    op.create_check_constraint(
        op.f(OWNER_CONSTRAINT),
        TABLE,
        CONTACT_OWNER_CHECK,
        schema=SCHEMA
    )

    # Install the replacement unique index before
    # removing the original uniqueness restriction.

    op.create_index(
        CONTACT_INDEX,
        TABLE,
        ["user_id", "purpose"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text(
            OPEN_USER_CHALLENGE
        )
    )

    op.drop_index(
        LEGACY_INDEX,
        table_name=TABLE,
        schema=SCHEMA
    )


# ==========================================
# 6. PROTECTED DATABASE DOWNGRADE
# ==========================================

def downgrade() -> None:
    """Restore original OTP constraints without data loss."""

    op.execute(
        sa.text("SET LOCAL lock_timeout = '5s'")
    )

    op.execute(
        sa.text("SET LOCAL statement_timeout = '60s'")
    )

    # Hold the table lock throughout validation and
    # schema restoration to prevent race conditions.

    op.execute(
        sa.text(
            "LOCK TABLE docuflow.otp_challenges "
            "IN ACCESS EXCLUSIVE MODE"
        )
    )

    # Refuse to downgrade when incompatible contact
    # change records exist, including historical,
    # consumed, expired and invalidated challenges.
    #
    # Never silently delete authentication records.

    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (
                    SELECT 1
                    FROM docuflow.otp_challenges
                    WHERE purpose IN (
                        'email_change',
                        'phone_change'
                    )
                ) THEN
                    RAISE EXCEPTION
                        'Downgrade blocked: contact-change OTP records exist.';
                END IF;

                IF EXISTS (
                    SELECT user_id
                    FROM docuflow.otp_challenges
                    WHERE user_id IS NOT NULL
                      AND consumed_at IS NULL
                      AND invalidated_at IS NULL
                    GROUP BY user_id
                    HAVING COUNT(*) > 1
                ) THEN
                    RAISE EXCEPTION
                        'Downgrade blocked: multiple unresolved user challenges exist.';
                END IF;
            END
            $$;
            """
        )
    )

    # Restore the original unique index before
    # removing the expanded purpose-specific index.

    op.create_index(
        LEGACY_INDEX,
        TABLE,
        ["user_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text(
            OPEN_USER_CHALLENGE
        )
    )

    op.drop_index(
        CONTACT_INDEX,
        table_name=TABLE,
        schema=SCHEMA
    )

    # Restore the original verification constraints.

    op.drop_constraint(
        op.f(OWNER_CONSTRAINT),
        TABLE,
        schema=SCHEMA,
        type_="check"
    )

    op.drop_constraint(
        op.f(PURPOSE_CONSTRAINT),
        TABLE,
        schema=SCHEMA,
        type_="check"
    )

    op.create_check_constraint(
        op.f(PURPOSE_CONSTRAINT),
        TABLE,
        LEGACY_PURPOSE_CHECK,
        schema=SCHEMA
    )

    op.create_check_constraint(
        op.f(OWNER_CONSTRAINT),
        TABLE,
        LEGACY_OWNER_CHECK,
        schema=SCHEMA
    )