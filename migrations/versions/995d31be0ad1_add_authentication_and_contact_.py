"""add authentication and contact verification

Revision ID: 995d31be0ad1
Revises: 3a63078b09d2
Create Date: 2026-12-06 02:19:54.938629

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# ==========================================
# 1. MIGRATION IDENTIFIERS
# ==========================================

revision: str = "995d31be0ad1"

down_revision: Union[str, Sequence[str], None] = "3a63078b09d2"

branch_labels: Union[str, Sequence[str], None] = None

depends_on: Union[str, Sequence[str], None] = None


# ==========================================
# 2. UPGRADE DATABASE
# ==========================================

def upgrade() -> None:

    """Upgrade database authentication schema."""

    # ======================================
    # PENDING REGISTRATIONS
    # ======================================

    op.create_table(
        "pending_registrations",

        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "registration_token_hash",
            sa.String(length=64),
            nullable=False
        ),

        sa.Column(
            "full_name",
            sa.String(length=120),
            nullable=False
        ),

        sa.Column(
            "email",
            sa.String(length=254),
            nullable=False
        ),

        sa.Column(
            "phone_number",
            sa.String(length=16),
            nullable=False
        ),

        sa.Column(
            "email_verified_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.Column(
            "phone_verified_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),

        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),

        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.CheckConstraint(
            "expires_at <= created_at + INTERVAL '1 hour'",
            name=op.f(
                "ck_pending_registrations_maximum_lifetime"
            )
        ),

        sa.CheckConstraint(
            "phone_number ~ '^[+][1-9][0-9]{1,14}$'",
            name=op.f(
                "ck_pending_registrations_phone_e164"
            )
        ),

        sa.CheckConstraint(
            "registration_token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f(
                "ck_pending_registrations_token_hash_format"
            )
        ),

        sa.CheckConstraint(
            "consumed_at IS NULL OR ("
            "email_verified_at IS NOT NULL "
            "AND phone_verified_at IS NOT NULL "
            "AND consumed_at >= phone_verified_at "
            "AND consumed_at < expires_at"
            ")",
            name=op.f(
                "ck_pending_registrations_consumption_requires_verification"
            )
        ),

        sa.CheckConstraint(
            "email = btrim(email) "
            "AND char_length(email) > 0 "
            'AND email = lower(email COLLATE "C") '
            "AND octet_length(email) = char_length(email)",
            name=op.f(
                "ck_pending_registrations_email_canonical"
            )
        ),

        sa.CheckConstraint(
            "email_verified_at IS NULL OR ("
            "email_verified_at >= created_at "
            "AND email_verified_at < expires_at"
            ")",
            name=op.f(
                "ck_pending_registrations_email_verification_validity"
            )
        ),

        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f(
                "ck_pending_registrations_expiration_after_creation"
            )
        ),

        sa.CheckConstraint(
            "full_name = btrim(full_name) "
            "AND char_length(full_name) > 0",
            name=op.f(
                "ck_pending_registrations_full_name_nonblank"
            )
        ),

        sa.CheckConstraint(
            "phone_verified_at IS NULL OR ("
            "email_verified_at IS NOT NULL "
            "AND phone_verified_at >= email_verified_at "
            "AND phone_verified_at < expires_at"
            ")",
            name=op.f(
                "ck_pending_registrations_phone_verification_order"
            )
        ),

        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_pending_registrations")
        ),

        sa.UniqueConstraint(
            "registration_token_hash",
            name=op.f(
                "uq_pending_registrations_registration_token_hash"
            )
        ),

        schema="docuflow"
    )

    op.create_index(
        "ix_pending_registrations_email",
        "pending_registrations",
        ["email"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_pending_registrations_expires_at",
        "pending_registrations",
        ["expires_at"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_pending_registrations_phone_number",
        "pending_registrations",
        ["phone_number"],
        unique=False,
        schema="docuflow"
    )


    # ======================================
    # AUTHENTICATION SESSIONS
    # ======================================

    op.create_table(
        "auth_sessions",

        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "user_id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "access_token_hash",
            sa.String(length=64),
            nullable=False
        ),

        sa.Column(
            "access_expires_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),

        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),

        sa.Column(
            "revoked_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.Column(
            "remember_me",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),

        sa.CheckConstraint(
            "access_token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f(
                "ck_auth_sessions_access_token_hash_format"
            )
        ),

        sa.CheckConstraint(
            "expires_at <= created_at + INTERVAL '168 hours'",
            name=op.f(
                "ck_auth_sessions_maximum_session_lifetime"
            )
        ),

        sa.CheckConstraint(
            "remember_me OR expires_at <= "
            "created_at + INTERVAL '24 hours'",
            name=op.f(
                "ck_auth_sessions_standard_session_lifetime"
            )
        ),

        sa.CheckConstraint(
            "access_expires_at <= expires_at",
            name=op.f(
                "ck_auth_sessions_access_within_session"
            )
        ),

        sa.CheckConstraint(
            "access_expires_at > created_at",
            name=op.f(
                "ck_auth_sessions_access_expiration_after_creation"
            )
        ),

        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f(
                "ck_auth_sessions_expiration_after_creation"
            )
        ),

        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name=op.f(
                "ck_auth_sessions_revocation_after_creation"
            )
        ),

        sa.ForeignKeyConstraint(
            ["user_id"],
            ["docuflow.users.id"],
            name=op.f("fk_auth_sessions_user_id_users"),
            ondelete="CASCADE"
        ),

        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_auth_sessions")
        ),

        sa.UniqueConstraint(
            "access_token_hash",
            name=op.f(
                "uq_auth_sessions_access_token_hash"
            )
        ),

        schema="docuflow"
    )

    op.create_index(
        "ix_auth_sessions_expires_at",
        "auth_sessions",
        ["expires_at"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_auth_sessions_user_id",
        "auth_sessions",
        ["user_id"],
        unique=False,
        schema="docuflow"
    )


    # ======================================
    # OTP VERIFICATION CHALLENGES
    # ======================================

    op.create_table(
        "otp_challenges",

        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "pending_registration_id",
            sa.Uuid(),
            nullable=True
        ),

        sa.Column(
            "user_id",
            sa.Uuid(),
            nullable=True
        ),

        sa.Column(
            "channel",
            sa.String(length=10),
            nullable=False
        ),

        sa.Column(
            "purpose",
            sa.String(length=20),
            nullable=False
        ),

        sa.Column(
            "destination",
            sa.String(length=254),
            nullable=False
        ),

        sa.Column(
            "otp_digest",
            sa.String(length=64),
            nullable=False
        ),

        sa.Column(
            "failed_attempts",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False
        ),

        sa.Column(
            "max_attempts",
            sa.Integer(),
            server_default=sa.text("5"),
            nullable=False
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),

        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),

        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.Column(
            "invalidated_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.CheckConstraint(
            "("
            "purpose = 'registration' "
            "AND pending_registration_id IS NOT NULL "
            "AND user_id IS NULL"
            ") OR ("
            "purpose = 'password_reset' "
            "AND pending_registration_id IS NULL "
            "AND user_id IS NOT NULL "
            "AND channel = 'email'"
            ")",
            name=op.f(
                "ck_otp_challenges_valid_challenge_owner"
            )
        ),

        sa.CheckConstraint(
            "channel IN ('email', 'sms')",
            name=op.f(
                "ck_otp_challenges_valid_channel"
            )
        ),

        sa.CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '600 seconds'",
            name=op.f(
                "ck_otp_challenges_maximum_lifetime"
            )
        ),

        sa.CheckConstraint(
            "otp_digest ~ '^[0-9a-f]{64}$'",
            name=op.f(
                "ck_otp_challenges_digest_format"
            )
        ),

        sa.CheckConstraint(
            "purpose IN ('registration', 'password_reset')",
            name=op.f(
                "ck_otp_challenges_valid_purpose"
            )
        ),

        sa.CheckConstraint(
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
            name=op.f(
                "ck_otp_challenges_valid_destination"
            )
        ),

        sa.CheckConstraint(
            "consumed_at IS NULL OR ("
            "consumed_at >= created_at "
            "AND consumed_at < expires_at "
            "AND failed_attempts < max_attempts"
            ")",
            name=op.f(
                "ck_otp_challenges_valid_consumption"
            )
        ),

        sa.CheckConstraint(
            "consumed_at IS NULL "
            "OR invalidated_at IS NULL",
            name=op.f(
                "ck_otp_challenges_exclusive_terminal_state"
            )
        ),

        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f(
                "ck_otp_challenges_expiration_after_creation"
            )
        ),

        sa.CheckConstraint(
            "failed_attempts >= 0 "
            "AND failed_attempts <= max_attempts",
            name=op.f(
                "ck_otp_challenges_failed_attempt_bounds"
            )
        ),

        sa.CheckConstraint(
            "invalidated_at IS NULL "
            "OR invalidated_at >= created_at",
            name=op.f(
                "ck_otp_challenges_valid_invalidation"
            )
        ),

        sa.CheckConstraint(
            "max_attempts BETWEEN 1 AND 5",
            name=op.f(
                "ck_otp_challenges_maximum_attempts"
            )
        ),

        sa.ForeignKeyConstraint(
            ["pending_registration_id"],
            ["docuflow.pending_registrations.id"],
            name=op.f(
                "fk_otp_challenges_pending_registration_id_pending_registrations"
            ),
            ondelete="CASCADE"
        ),

        sa.ForeignKeyConstraint(
            ["user_id"],
            ["docuflow.users.id"],
            name=op.f(
                "fk_otp_challenges_user_id_users"
            ),
            ondelete="CASCADE"
        ),

        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_otp_challenges")
        ),

        schema="docuflow"
    )

    op.create_index(
        "ix_otp_challenges_destination_created_at",
        "otp_challenges",
        ["channel", "destination", "created_at"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_otp_challenges_expires_at",
        "otp_challenges",
        ["expires_at"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_otp_challenges_registration_id",
        "otp_challenges",
        ["pending_registration_id"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_otp_challenges_user_id",
        "otp_challenges",
        ["user_id"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "uq_otp_challenges_open_recovery",
        "otp_challenges",
        ["user_id"],
        unique=True,
        schema="docuflow",
        postgresql_where=sa.text(
            "user_id IS NOT NULL "
            "AND consumed_at IS NULL "
            "AND invalidated_at IS NULL"
        )
    )

    op.create_index(
        "uq_otp_challenges_open_registration",
        "otp_challenges",
        ["pending_registration_id", "channel"],
        unique=True,
        schema="docuflow",
        postgresql_where=sa.text(
            "pending_registration_id IS NOT NULL "
            "AND consumed_at IS NULL "
            "AND invalidated_at IS NULL"
        )
    )


    # ======================================
    # AUTHENTICATION REFRESH TOKENS
    # ======================================

    op.create_table(
        "auth_refresh_tokens",

        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "session_id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "token_hash",
            sa.String(length=64),
            nullable=False
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),

        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),

        sa.Column(
            "used_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.CheckConstraint(
            "expires_at <= created_at + INTERVAL '168 hours'",
            name=op.f(
                "ck_auth_refresh_tokens_maximum_token_lifetime"
            )
        ),

        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f(
                "ck_auth_refresh_tokens_token_hash_format"
            )
        ),

        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f(
                "ck_auth_refresh_tokens_expiration_after_creation"
            )
        ),

        sa.CheckConstraint(
            "used_at IS NULL OR used_at < expires_at",
            name=op.f(
                "ck_auth_refresh_tokens_usage_before_expiration"
            )
        ),

        sa.CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name=op.f(
                "ck_auth_refresh_tokens_usage_after_creation"
            )
        ),

        sa.ForeignKeyConstraint(
            ["session_id"],
            ["docuflow.auth_sessions.id"],
            name=op.f(
                "fk_auth_refresh_tokens_session_id_auth_sessions"
            ),
            ondelete="CASCADE"
        ),

        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_auth_refresh_tokens")
        ),

        sa.UniqueConstraint(
            "token_hash",
            name=op.f(
                "uq_auth_refresh_tokens_token_hash"
            )
        ),

        schema="docuflow"
    )

    op.create_index(
        "ix_auth_refresh_tokens_expires_at",
        "auth_refresh_tokens",
        ["expires_at"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_auth_refresh_tokens_session_id",
        "auth_refresh_tokens",
        ["session_id"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "uq_auth_refresh_tokens_unconsumed_session",
        "auth_refresh_tokens",
        ["session_id"],
        unique=True,
        schema="docuflow",
        postgresql_where=sa.text(
            "used_at IS NULL"
        )
    )


    # ======================================
    # PASSWORD RESET CREDENTIALS
    # ======================================

    op.create_table(
        "password_reset_credentials",

        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "user_id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "otp_challenge_id",
            sa.Uuid(),
            nullable=False
        ),

        sa.Column(
            "token_hash",
            sa.String(length=64),
            nullable=False
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),

        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),

        sa.Column(
            "consumed_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.Column(
            "invalidated_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),

        sa.CheckConstraint(
            "expires_at <= created_at + "
            "INTERVAL '900 seconds'",
            name=op.f(
                "ck_password_reset_credentials_maximum_lifetime"
            )
        ),

        sa.CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f(
                "ck_password_reset_credentials_token_hash_format"
            )
        ),

        sa.CheckConstraint(
            "consumed_at IS NULL OR ("
            "consumed_at >= created_at "
            "AND consumed_at < expires_at"
            ")",
            name=op.f(
                "ck_password_reset_credentials_valid_consumption"
            )
        ),

        sa.CheckConstraint(
            "consumed_at IS NULL "
            "OR invalidated_at IS NULL",
            name=op.f(
                "ck_password_reset_credentials_exclusive_terminal_state"
            )
        ),

        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f(
                "ck_password_reset_credentials_expiration_after_creation"
            )
        ),

        sa.CheckConstraint(
            "invalidated_at IS NULL "
            "OR invalidated_at >= created_at",
            name=op.f(
                "ck_password_reset_credentials_valid_invalidation"
            )
        ),

        sa.ForeignKeyConstraint(
            ["otp_challenge_id"],
            ["docuflow.otp_challenges.id"],
            name=op.f(
                "fk_password_reset_credentials_otp_challenge_id_otp_challenges"
            ),
            ondelete="CASCADE"
        ),

        sa.ForeignKeyConstraint(
            ["user_id"],
            ["docuflow.users.id"],
            name=op.f(
                "fk_password_reset_credentials_user_id_users"
            ),
            ondelete="CASCADE"
        ),

        sa.PrimaryKeyConstraint(
            "id",
            name=op.f(
                "pk_password_reset_credentials"
            )
        ),

        sa.UniqueConstraint(
            "otp_challenge_id",
            name=op.f(
                "uq_password_reset_credentials_otp_challenge_id"
            )
        ),

        sa.UniqueConstraint(
            "token_hash",
            name=op.f(
                "uq_password_reset_credentials_token_hash"
            )
        ),

        schema="docuflow"
    )

    op.create_index(
        "ix_password_reset_credentials_expires_at",
        "password_reset_credentials",
        ["expires_at"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "ix_password_reset_credentials_user_id",
        "password_reset_credentials",
        ["user_id"],
        unique=False,
        schema="docuflow"
    )

    op.create_index(
        "uq_password_reset_credentials_open_user",
        "password_reset_credentials",
        ["user_id"],
        unique=True,
        schema="docuflow",
        postgresql_where=sa.text(
            "consumed_at IS NULL "
            "AND invalidated_at IS NULL"
        )
    )


    # ======================================
    # EXTEND EXISTING USERS TABLE
    # ======================================

    op.add_column(
        "users",
        sa.Column(
            "full_name",
            sa.String(length=120),
            nullable=True
        ),
        schema="docuflow"
    )

    op.add_column(
        "users",
        sa.Column(
            "password_hash",
            sa.String(length=255),
            nullable=True
        ),
        schema="docuflow"
    )

    op.add_column(
        "users",
        sa.Column(
            "phone_number",
            sa.String(length=16),
            nullable=True
        ),
        schema="docuflow"
    )

    op.add_column(
        "users",
        sa.Column(
            "email_verified_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),
        schema="docuflow"
    )

    op.add_column(
        "users",
        sa.Column(
            "phone_verified_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),
        schema="docuflow"
    )

    op.add_column(
        "users",
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False
        ),
        schema="docuflow"
    )

    op.add_column(
        "users",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),
        schema="docuflow"
    )

    op.create_unique_constraint(
        op.f("uq_users_phone_number"),
        "users",
        ["phone_number"],
        schema="docuflow"
    )


    # ======================================
    # MANUALLY ADD MISSING CHECK CONSTRAINTS
    # ======================================

    # 1. Canonical email representation.

    op.create_check_constraint(
        op.f("ck_users_email_canonical"),
        "users",
        'email = lower(email COLLATE "C") '
        "AND octet_length(email) = char_length(email)",
        schema="docuflow"
    )

    # 2. Standardized mobile number representation.

    op.create_check_constraint(
        op.f("ck_users_phone_e164"),
        "users",
        "phone_number IS NULL OR "
        "phone_number ~ '^[+][1-9][0-9]{1,14}$'",
        schema="docuflow"
    )

    # 3. Nonempty full name.

    op.create_check_constraint(
        op.f("ck_users_full_name_nonblank"),
        "users",
        "full_name IS NULL OR "
        "(full_name = btrim(full_name) "
        "AND char_length(full_name) > 0)",
        schema="docuflow"
    )

    # 4. Nonempty password hash.

    op.create_check_constraint(
        op.f("ck_users_password_hash_nonblank"),
        "users",
        "password_hash IS NULL OR "
        "char_length(btrim(password_hash)) > 0",
        schema="docuflow"
    )

    # 5. Phone verification requires a phone number.

    op.create_check_constraint(
        op.f(
            "ck_users_phone_verification_requires_number"
        ),
        "users",
        "phone_verified_at IS NULL "
        "OR phone_number IS NOT NULL",
        schema="docuflow"
    )

    # 6. Active accounts require complete authentication.

    op.create_check_constraint(
        op.f("ck_users_active_account_complete"),
        "users",
        "NOT is_active OR ("
        "full_name IS NOT NULL "
        "AND password_hash IS NOT NULL "
        "AND phone_number IS NOT NULL "
        "AND email_verified_at IS NOT NULL "
        "AND phone_verified_at IS NOT NULL"
        ")",
        schema="docuflow"
    )


# ==========================================
# 3. DOWNGRADE DATABASE
# ==========================================

def downgrade() -> None:

    """Downgrade database authentication schema."""

    # WARNING:
    # Downgrading removes authentication data.
    # Never downgrade a populated production database
    # without an appropriate backup and recovery plan.


    # ======================================
    # REMOVE NEW USER CHECK CONSTRAINTS
    # ======================================

    op.drop_constraint(
        op.f("ck_users_active_account_complete"),
        "users",
        schema="docuflow",
        type_="check"
    )

    op.drop_constraint(
        op.f(
            "ck_users_phone_verification_requires_number"
        ),
        "users",
        schema="docuflow",
        type_="check"
    )

    op.drop_constraint(
        op.f("ck_users_password_hash_nonblank"),
        "users",
        schema="docuflow",
        type_="check"
    )

    op.drop_constraint(
        op.f("ck_users_full_name_nonblank"),
        "users",
        schema="docuflow",
        type_="check"
    )

    op.drop_constraint(
        op.f("ck_users_phone_e164"),
        "users",
        schema="docuflow",
        type_="check"
    )

    op.drop_constraint(
        op.f("ck_users_email_canonical"),
        "users",
        schema="docuflow",
        type_="check"
    )


    # ======================================
    # REMOVE NEW USER FIELDS
    # ======================================

    op.drop_constraint(
        op.f("uq_users_phone_number"),
        "users",
        schema="docuflow",
        type_="unique"
    )

    op.drop_column(
        "users",
        "updated_at",
        schema="docuflow"
    )

    op.drop_column(
        "users",
        "is_active",
        schema="docuflow"
    )

    op.drop_column(
        "users",
        "phone_verified_at",
        schema="docuflow"
    )

    op.drop_column(
        "users",
        "email_verified_at",
        schema="docuflow"
    )

    op.drop_column(
        "users",
        "phone_number",
        schema="docuflow"
    )

    op.drop_column(
        "users",
        "password_hash",
        schema="docuflow"
    )

    op.drop_column(
        "users",
        "full_name",
        schema="docuflow"
    )


    # ======================================
    # REMOVE PASSWORD RESET CREDENTIALS
    # ======================================

    op.drop_index(
        "uq_password_reset_credentials_open_user",
        table_name="password_reset_credentials",
        schema="docuflow",
        postgresql_where=sa.text(
            "consumed_at IS NULL "
            "AND invalidated_at IS NULL"
        )
    )

    op.drop_index(
        "ix_password_reset_credentials_user_id",
        table_name="password_reset_credentials",
        schema="docuflow"
    )

    op.drop_index(
        "ix_password_reset_credentials_expires_at",
        table_name="password_reset_credentials",
        schema="docuflow"
    )

    op.drop_table(
        "password_reset_credentials",
        schema="docuflow"
    )


    # ======================================
    # REMOVE REFRESH TOKENS
    # ======================================

    op.drop_index(
        "uq_auth_refresh_tokens_unconsumed_session",
        table_name="auth_refresh_tokens",
        schema="docuflow",
        postgresql_where=sa.text(
            "used_at IS NULL"
        )
    )

    op.drop_index(
        "ix_auth_refresh_tokens_session_id",
        table_name="auth_refresh_tokens",
        schema="docuflow"
    )

    op.drop_index(
        "ix_auth_refresh_tokens_expires_at",
        table_name="auth_refresh_tokens",
        schema="docuflow"
    )

    op.drop_table(
        "auth_refresh_tokens",
        schema="docuflow"
    )


    # ======================================
    # REMOVE OTP CHALLENGES
    # ======================================

    op.drop_index(
        "uq_otp_challenges_open_registration",
        table_name="otp_challenges",
        schema="docuflow",
        postgresql_where=sa.text(
            "pending_registration_id IS NOT NULL "
            "AND consumed_at IS NULL "
            "AND invalidated_at IS NULL"
        )
    )

    op.drop_index(
        "uq_otp_challenges_open_recovery",
        table_name="otp_challenges",
        schema="docuflow",
        postgresql_where=sa.text(
            "user_id IS NOT NULL "
            "AND consumed_at IS NULL "
            "AND invalidated_at IS NULL"
        )
    )

    op.drop_index(
        "ix_otp_challenges_user_id",
        table_name="otp_challenges",
        schema="docuflow"
    )

    op.drop_index(
        "ix_otp_challenges_registration_id",
        table_name="otp_challenges",
        schema="docuflow"
    )

    op.drop_index(
        "ix_otp_challenges_expires_at",
        table_name="otp_challenges",
        schema="docuflow"
    )

    op.drop_index(
        "ix_otp_challenges_destination_created_at",
        table_name="otp_challenges",
        schema="docuflow"
    )

    op.drop_table(
        "otp_challenges",
        schema="docuflow"
    )


    # ======================================
    # REMOVE AUTHENTICATION SESSIONS
    # ======================================

    op.drop_index(
        "ix_auth_sessions_user_id",
        table_name="auth_sessions",
        schema="docuflow"
    )

    op.drop_index(
        "ix_auth_sessions_expires_at",
        table_name="auth_sessions",
        schema="docuflow"
    )

    op.drop_table(
        "auth_sessions",
        schema="docuflow"
    )


    # ======================================
    # REMOVE PENDING REGISTRATIONS
    # ======================================

    op.drop_index(
        "ix_pending_registrations_phone_number",
        table_name="pending_registrations",
        schema="docuflow"
    )

    op.drop_index(
        "ix_pending_registrations_expires_at",
        table_name="pending_registrations",
        schema="docuflow"
    )

    op.drop_index(
        "ix_pending_registrations_email",
        table_name="pending_registrations",
        schema="docuflow"
    )

    op.drop_table(
        "pending_registrations",
        schema="docuflow"
    )