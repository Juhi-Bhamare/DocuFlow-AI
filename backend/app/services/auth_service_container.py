# DOCUFLOW AI - CENTRAL AUTHENTICATION SERVICE CONTAINER

from dataclasses import dataclass
from threading import BoundedSemaphore

from .database_connection import DatabaseConnection

from .auth_config import (
    AuthSettings,
    load_auth_settings
)

from .rate_limit_config import load_rate_limit_settings
from .rate_limit_service import RateLimitService

from .email_delivery_config import build_email_delivery_service
from .email_delivery_service import EmailDeliveryService

from .sms_delivery_config import build_sms_delivery_service
from .sms_delivery_service import SMSDeliveryService

from .otp_challenge_service import OTPChallengeService
from .registration_otp_service import RegistrationOTPService
from .pending_registration_service import PendingRegistrationService
from .account_creation_service import AccountCreationService
from .login_credential_service import LoginCredentialService
from .auth_session_service import AuthSessionService
from .access_token_service import AccessTokenService
from .user_profile_service import UserProfileService
from .refresh_token_service import RefreshTokenService
from .session_revocation_service import SessionRevocationService

from .password_recovery_request_service import (
    PasswordRecoveryRequestService
)

from .password_recovery_verification_service import (
    PasswordRecoveryVerificationService
)

from .password_reset_service import PasswordResetService
from .password_change_service import PasswordChangeService
from .contact_change_service import ContactChangeService


# ==========================================
# 1. AUTHENTICATION SERVICE CONTAINER
# ==========================================

@dataclass(frozen=True, repr=False)
class AuthenticationServices:

    database: DatabaseConnection
    settings: AuthSettings

    hash_slots: BoundedSemaphore
    rate_limiter: RateLimitService

    email_delivery: EmailDeliveryService
    sms_delivery: SMSDeliveryService

    otp_challenges: OTPChallengeService
    pending_registration: PendingRegistrationService
    registration_otp: RegistrationOTPService
    account_creation: AccountCreationService

    login_credentials: LoginCredentialService
    sessions: AuthSessionService
    access_tokens: AccessTokenService
    user_profiles: UserProfileService
    refresh_tokens: RefreshTokenService
    session_revocation: SessionRevocationService

    recovery_request: PasswordRecoveryRequestService
    recovery_verification: PasswordRecoveryVerificationService

    password_reset: PasswordResetService
    password_change: PasswordChangeService
    contact_changes: ContactChangeService


# ==========================================
# 2. INITIALIZE SHARED AUTHENTICATION SERVICES
# ==========================================

def create_auth_services(
    *,
    database: DatabaseConnection,
    settings: AuthSettings,
    rate_limiter: RateLimitService,
    email_delivery: EmailDeliveryService,
    sms_delivery: SMSDeliveryService
) -> AuthenticationServices:

    if not isinstance(settings, AuthSettings):
        raise ValueError(
            "Invalid authentication configuration."
        )

    # One shared concurrency limit for expensive
    # Argon2id operations within this application.

    hash_slots = BoundedSemaphore(
        settings.password_hash_concurrency
    )

    # ======================================
    # OTP INFRASTRUCTURE
    # ======================================

    otp_challenges = OTPChallengeService(
        settings
    )

    # ======================================
    # REGISTRATION SERVICES
    # ======================================

    pending_registration = PendingRegistrationService(
        database=database,
        settings=settings,
        rate_limiter=rate_limiter
    )

    registration_otp = RegistrationOTPService(
        database=database,
        challenge_service=otp_challenges,
        rate_limiter=rate_limiter,
        email_delivery=email_delivery,
        sms_delivery=sms_delivery
    )

    account_creation = AccountCreationService(
        database=database,
        settings=settings,
        hash_slots=hash_slots
    )

    # ======================================
    # LOGIN AND SESSION SERVICES
    # ======================================

    login_credentials = LoginCredentialService(
        database=database,
        settings=settings,
        rate_limiter=rate_limiter,
        hash_slots=hash_slots
    )

    sessions = AuthSessionService(
        database=database,
        settings=settings,
        credential_service=login_credentials
    )

    access_tokens = AccessTokenService(
        database
    )

    user_profiles = UserProfileService(
        database
    )

    refresh_tokens = RefreshTokenService(
        database,
        settings
    )

    session_revocation = SessionRevocationService(
        database
    )

    # ======================================
    # PASSWORD RECOVERY SERVICES
    # ======================================

    recovery_request = PasswordRecoveryRequestService(
        database=database,
        challenge_service=otp_challenges,
        rate_limiter=rate_limiter,
        email_delivery=email_delivery
    )

    recovery_verification = (
        PasswordRecoveryVerificationService(
            database=database,
            settings=settings,
            challenge_service=otp_challenges,
            rate_limiter=rate_limiter
        )
    )

    password_reset = PasswordResetService(
        database=database,
        settings=settings,
        rate_limiter=rate_limiter,
        hash_slots=hash_slots
    )

    password_change = PasswordChangeService(
        database=database,
        settings=settings,
        credential_service=login_credentials,
        hash_slots=hash_slots
    )

    # ======================================
    # RETURN COMPLETE SERVICE CONTAINER
    # ======================================

    return AuthenticationServices(
        database=database,
        settings=settings,
        hash_slots=hash_slots,
        rate_limiter=rate_limiter,
        email_delivery=email_delivery,
        sms_delivery=sms_delivery,
        otp_challenges=otp_challenges,
        pending_registration=pending_registration,
        registration_otp=registration_otp,
        account_creation=account_creation,
        login_credentials=login_credentials,
        sessions=sessions,
        access_tokens=access_tokens,
        user_profiles=user_profiles,
        refresh_tokens=refresh_tokens,
        session_revocation=session_revocation,
        recovery_request=recovery_request,
        recovery_verification=recovery_verification,
        password_reset=password_reset,
        password_change=password_change,
        contact_changes=ContactChangeService(database, login_credentials, access_tokens, otp_challenges, rate_limiter, email_delivery, sms_delivery)
    )


# ==========================================
# 3. BUILD SERVICES FROM CONFIGURATION
# ==========================================

def build_auth_services(
    database: DatabaseConnection
) -> AuthenticationServices:

    # Load existing configuration from environment
    # variables and the protected .env file.

    settings = load_auth_settings()

    rate_settings = load_rate_limit_settings()

    rate_limiter = (
        rate_settings.build_rate_limit_service(
            database
        )
    )

    email_delivery = build_email_delivery_service()

    sms_delivery = build_sms_delivery_service()

    # No new database connection is created.
    # Reuse the application-owned DatabaseConnection.

    return create_auth_services(
        database=database,
        settings=settings,
        rate_limiter=rate_limiter,
        email_delivery=email_delivery,
        sms_delivery=sms_delivery
    )


# ==========================================
# 4. AUTOMATED CONTAINER TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from dataclasses import FrozenInstanceError
    from unittest.mock import MagicMock, patch

    from pydantic import SecretStr

    from .password_service import PasswordService

    from .sms_delivery_service import (
        LocalSMSDeliveryService
    )

    from .account_creation_service import (
        AccountCreationBusyError
    )

    from .login_credential_service import (
        LoginBusyError
    )

    from .password_reset_service import (
        PasswordResetBusyError
    )

    from .password_change_service import (
        PasswordChangeBusyError
    )


    class AuthenticationContainerTests(
        unittest.TestCase
    ):

        def setUp(self):

            self.database = MagicMock()

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64),
                password_hash_concurrency=2
            )

            self.rate_limiter = MagicMock()
            self.email_delivery = MagicMock()

            self.sms_delivery = LocalSMSDeliveryService(
                app_env="test"
            )

            self.services = create_auth_services(
                database=self.database,
                settings=self.settings,
                rate_limiter=self.rate_limiter,
                email_delivery=self.email_delivery,
                sms_delivery=self.sms_delivery
            )

        # ==================================
        # SERVICE INITIALIZATION
        # ==================================

        def test_all_services_initialized(self):

            expected = (
                (
                    self.services.otp_challenges,
                    OTPChallengeService
                ),
                (
                    self.services.pending_registration,
                    PendingRegistrationService
                ),
                (
                    self.services.registration_otp,
                    RegistrationOTPService
                ),
                (
                    self.services.account_creation,
                    AccountCreationService
                ),
                (
                    self.services.login_credentials,
                    LoginCredentialService
                ),
                (
                    self.services.sessions,
                    AuthSessionService
                ),
                (
                    self.services.access_tokens,
                    AccessTokenService
                ),
                (
                    self.services.user_profiles,
                    UserProfileService
                ),
                (
                    self.services.refresh_tokens,
                    RefreshTokenService
                ),
                (
                    self.services.session_revocation,
                    SessionRevocationService
                ),
                (
                    self.services.recovery_request,
                    PasswordRecoveryRequestService
                ),
                (
                    self.services.recovery_verification,
                    PasswordRecoveryVerificationService
                ),
                (
                    self.services.password_reset,
                    PasswordResetService
                ),
                (
                    self.services.password_change,
                    PasswordChangeService
                )
            )

            for service, expected_type in expected:

                self.assertIsInstance(
                    service,
                    expected_type
                )

        def test_existing_database_reused(self):

            self.assertIs(
                self.services.database,
                self.database
            )

            for service in (
                self.services.pending_registration,
                self.services.account_creation,
                self.services.login_credentials,
                self.services.sessions,
                self.services.access_tokens,
                self.services.user_profiles,
                self.services.refresh_tokens,
                self.services.session_revocation,
                self.services.recovery_request,
                self.services.recovery_verification,
                self.services.password_reset,
                self.services.password_change
            ):

                self.assertIs(
                    service._database,
                    self.database
                )

        def test_shared_configuration(self):

            self.assertIs(
                self.services.settings,
                self.settings
            )

        # ==================================
        # SHARED HASHING CAPACITY
        # ==================================

        def test_shared_hashing_semaphore(self):

            for service in (
                self.services.account_creation,
                self.services.login_credentials,
                self.services.password_reset,
                self.services.password_change
            ):

                self.assertIs(
                    service._hash_slots,
                    self.services.hash_slots
                )

        def test_hashing_capacity_matches_configuration(self):

            slots = self.services.hash_slots

            acquired = 0

            try:

                for _ in range(
                    self.settings.password_hash_concurrency
                ):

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

        def test_exhausted_capacity_blocks_all_services(self):

            slots = self.services.hash_slots

            password = "Synthetic-Secure-Password!"

            password_hash = PasswordService().hash_password(
                password
            )

            acquired = 0

            try:

                for _ in range(
                    self.settings.password_hash_concurrency
                ):

                    self.assertTrue(
                        slots.acquire(blocking=False)
                    )

                    acquired += 1

                operations = (
                    (
                        lambda: self.services.account_creation
                        ._hash_password(password),
                        AccountCreationBusyError
                    ),
                    (
                        lambda: self.services.login_credentials
                        ._verify_password(
                            password,
                            password_hash
                        ),
                        LoginBusyError
                    ),
                    (
                        lambda: self.services.password_reset
                        ._hash_password(password),
                        PasswordResetBusyError
                    ),
                    (
                        lambda: self.services.password_change
                        ._hash_password(password),
                        PasswordChangeBusyError
                    )
                )

                for operation, expected_error in operations:

                    with self.assertRaises(expected_error):
                        operation()

            finally:

                for _ in range(acquired):
                    slots.release()

            # Operations become available again
            # when shared capacity is released.

            self.assertTrue(
                self.services.login_credentials
                ._verify_password(
                    password,
                    password_hash
                )
            )

        # ==================================
        # SHARED RATE LIMITING
        # ==================================

        def test_shared_rate_limiter(self):

            self.assertIs(
                self.services.rate_limiter,
                self.rate_limiter
            )

            for service in (
                self.services.pending_registration,
                self.services.login_credentials,
                self.services.recovery_request,
                self.services.recovery_verification,
                self.services.password_reset
            ):

                self.assertIs(
                    service._rate_limiter,
                    self.rate_limiter
                )

        # ==================================
        # SHARED CREDENTIAL VERIFICATION
        # ==================================

        def test_shared_login_credential_service(self):

            self.assertIs(
                self.services.sessions._credentials,
                self.services.login_credentials
            )

            self.assertIs(
                self.services.password_change._credentials,
                self.services.login_credentials
            )

        # ==================================
        # SHARED OTP AND DELIVERY SERVICES
        # ==================================

        def test_shared_otp_challenge_service(self):

            self.assertIs(
                self.services.recovery_request
                ._challenge_service,
                self.services.otp_challenges
            )

            self.assertIs(
                self.services.recovery_verification
                ._challenges,
                self.services.otp_challenges
            )

        def test_shared_delivery_services(self):

            self.assertIs(
                self.services.email_delivery,
                self.email_delivery
            )

            self.assertIs(
                self.services.sms_delivery,
                self.sms_delivery
            )

            self.assertIs(
                self.services.recovery_request
                ._email_delivery,
                self.email_delivery
            )

        # ==================================
        # STARTUP SIDE EFFECT PROTECTION
        # ==================================

        def test_initialization_does_not_write_database(self):

            self.database.transaction.assert_not_called()

            self.database.engine.connect.assert_not_called()

            self.database.engine.begin.assert_not_called()

        def test_initialization_does_not_send_messages(self):

            self.email_delivery.send_otp.assert_not_called()

            self.assertEqual(
                self.sms_delivery.message_count(),
                0
            )

        # ==================================
        # CONFIGURATION SAFETY
        # ==================================

        def test_invalid_settings_rejected(self):

            with self.assertRaises(ValueError):

                create_auth_services(
                    database=self.database,
                    settings=None,
                    rate_limiter=self.rate_limiter,
                    email_delivery=self.email_delivery,
                    sms_delivery=self.sms_delivery
                )

        def test_container_fields_are_immutable(self):

            with self.assertRaises(FrozenInstanceError):

                self.services.settings = None

        def test_container_repr_hides_configuration(self):

            representation = repr(self.services)

            self.assertNotIn(
                self.settings.otp_secret_key
                .get_secret_value(),
                representation
            )

            self.assertNotIn(
                "password_hash=",
                representation
            )

        # ==================================
        # CONFIGURATION FACTORY
        # ==================================

        def test_configuration_factory_wiring(self):

            rate_settings = MagicMock()

            rate_settings.build_rate_limit_service.return_value = (
                self.rate_limiter
            )

            with (
                patch(
                    f"{__name__}.load_auth_settings",
                    return_value=self.settings
                ) as load_auth,

                patch(
                    f"{__name__}.load_rate_limit_settings",
                    return_value=rate_settings
                ) as load_rate,

                patch(
                    f"{__name__}.build_email_delivery_service",
                    return_value=self.email_delivery
                ) as build_email,

                patch(
                    f"{__name__}.build_sms_delivery_service",
                    return_value=self.sms_delivery
                ) as build_sms
            ):

                services = build_auth_services(
                    self.database
                )

            load_auth.assert_called_once_with()
            load_rate.assert_called_once_with()
            build_email.assert_called_once_with()
            build_sms.assert_called_once_with()

            rate_settings.build_rate_limit_service.assert_called_once_with(
                self.database
            )

            self.assertIs(
                services.database,
                self.database
            )

            self.assertIs(
                services.rate_limiter,
                self.rate_limiter
            )

        def test_configuration_failure_prevents_initialization(self):

            with (
                patch(
                    f"{__name__}.load_auth_settings",
                    side_effect=RuntimeError(
                        "Synthetic configuration failure"
                    )
                ),

                patch(
                    f"{__name__}.create_auth_services"
                ) as create_services
            ):

                with self.assertRaises(RuntimeError):

                    build_auth_services(
                        self.database
                    )

                create_services.assert_not_called()


    unittest.main(verbosity=2)
