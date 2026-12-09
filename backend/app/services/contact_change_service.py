"""Authenticated, password-confirmed contact changes."""
from sqlalchemy import select, update, func, text
from sqlalchemy.exc import IntegrityError
from backend.app.db.model_registry import User, AuthSession, OTPChallenge, PasswordResetCredential
from backend.app.db.repositories.otp_challenge_repository import OTPRepositoryError
from .access_token_service import InvalidAccessToken
from .token_service import TokenService, TokenPurpose
from .email_service import normalize_email, EmailValidationError
from .phone_service import normalize_phone_number, PhoneValidationError
from .email_delivery_service import EmailDeliveryError, EmailDeliveryValidationError
from .sms_delivery_service import SMSDeliveryError, SMSDeliveryValidationError
from .otp_challenge_service import OTPEligibilityError, OTPResendCooldownError
from .rate_limit_service import RateLimitRequest

class ContactValidationError(ValueError): pass
class ContactUnavailableError(RuntimeError): pass
class ContactConflictError(RuntimeError): pass
class ContactDeliveryError(RuntimeError): pass
class ContactRateLimitError(RuntimeError):
    def __init__(self, retry_after_seconds):
        super().__init__("Contact verification rate limit reached.")
        self.retry_after_seconds = retry_after_seconds

class ContactChangeService:
    def __init__(self, database, credentials, access, challenges, limiter, email, sms):
        self.database = database
        self.credentials = credentials
        self.access = access
        self.challenges = challenges
        self.limiter = limiter
        self.email = email
        self.sms = sms
        self.tokens = TokenService()

    @staticmethod
    def _context(kind, destination):
        try:
            if kind == "email":
                return "email_change", "email", normalize_email(destination), User.email
            if kind == "phone":
                return "phone_change", "sms", normalize_phone_number(destination), User.phone_number
        except (EmailValidationError, PhoneValidationError):
            raise ContactValidationError("Invalid replacement contact.") from None
        raise ContactValidationError("Invalid contact type.")

    def _reserve(self, requests):
        result = self.limiter.reserve(requests)
        if not result.allowed:
            raise ContactRateLimitError(result.retry_after_seconds)

    def _proof(self, access_token, current_password, client_ip):
        principal = self.access.authenticate(access_token)
        with self.database.transaction() as session:
            email = session.execute(select(User.email).where(User.id == principal.user_id)).scalar_one_or_none()
        if email is None:
            raise InvalidAccessToken("Invalid access token.")
        proof = self.credentials.authenticate(email=email, password=current_password, client_ip=client_ip)
        if proof.user_id != principal.user_id:
            raise InvalidAccessToken("Invalid access token.")
        return principal, proof, self.tokens.hash_token(access_token, TokenPurpose.ACCESS)

    def _lock(self, session, principal, proof, token_hash):
        user = self.credentials.lock_verified_user(session, proof)
        record = session.execute(select(AuthSession).where(
            AuthSession.id == principal.session_id, AuthSession.user_id == principal.user_id
        ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
        now = session.execute(text("SELECT clock_timestamp()")).scalar_one()
        if (user.id != principal.user_id or record is None or record.revoked_at is not None
            or record.access_token_hash != token_hash
            or not record.created_at <= now < record.access_expires_at <= record.expires_at):
            raise InvalidAccessToken("Invalid access token.")
        return user, now

    @staticmethod
    def _available(session, user, column, destination):
        if getattr(user, column.key) == destination:
            raise ContactValidationError("Replacement must differ from current contact.")
        if session.execute(select(User.id).where(column == destination, User.id != user.id)).scalar_one_or_none() is not None:
            raise ContactConflictError("Replacement contact unavailable.")

    def request(self, *, kind, destination, access_token, current_password, client_ip):
        self._reserve([RateLimitRequest("otp_send_ip", client_ip)])
        purpose, channel, destination, column = self._context(kind, destination)
        principal, proof, token_hash = self._proof(access_token, current_password, client_ip)
        self._reserve([RateLimitRequest("otp_send_destination", destination), RateLimitRequest("otp_send_global", channel)])
        try:
            with self.database.transaction() as session:
                user, _ = self._lock(session, principal, proof, token_hash)
                self._available(session, user, column, destination)
                issued = self.challenges.issue(session, user_id=user.id, channel=channel, purpose=purpose, replacement_destination=destination)
        except (OTPRepositoryError, OTPEligibilityError):
            raise ContactUnavailableError("Contact verification unavailable.") from None
        try:
            (self.email if channel == "email" else self.sms).send_otp(recipient=issued.destination, code=issued.code, purpose=purpose)
        except (EmailDeliveryError, EmailDeliveryValidationError, SMSDeliveryError, SMSDeliveryValidationError):
            with self.database.transaction() as session:
                session.execute(select(User.id).where(User.id == principal.user_id).with_for_update())
                session.execute(update(OTPChallenge).where(
                    OTPChallenge.id == issued.challenge_id, OTPChallenge.user_id == principal.user_id,
                    OTPChallenge.purpose == purpose, OTPChallenge.consumed_at.is_(None), OTPChallenge.invalidated_at.is_(None)
                ).values(invalidated_at=func.greatest(func.clock_timestamp(), OTPChallenge.created_at)))
            raise ContactDeliveryError("Verification delivery failed.") from None
        return issued

    def verify(self, *, kind, destination, access_token, current_password, client_ip, challenge_id, code):
        self._reserve([RateLimitRequest("otp_verify_ip", client_ip)])
        purpose, channel, destination, column = self._context(kind, destination)
        principal, proof, token_hash = self._proof(access_token, current_password, client_ip)
        self._reserve([RateLimitRequest("otp_verify_destination", destination)])
        try:
            with self.database.transaction() as session:
                user, now = self._lock(session, principal, proof, token_hash)
                self._available(session, user, column, destination)
                decision = self.challenges.verify(session, user_id=user.id, channel=channel, purpose=purpose,
                    replacement_destination=destination, challenge_id=challenge_id, code=code)
                if decision is not None and decision.verified:
                    now = session.execute(text("SELECT clock_timestamp()")).scalar_one()
                    setattr(user, column.key, destination)
                    setattr(user, "email_verified_at" if kind == "email" else "phone_verified_at", now)
                    user.updated_at = now
                    session.flush()
                    for model in (OTPChallenge, PasswordResetCredential):
                        session.execute(update(model).where(model.user_id == user.id,
                            model.consumed_at.is_(None), model.invalidated_at.is_(None)
                        ).values(invalidated_at=func.greatest(now, model.created_at)))
                    session.execute(update(AuthSession).where(AuthSession.user_id == user.id,
                        AuthSession.revoked_at.is_(None)).values(revoked_at=func.greatest(now, AuthSession.created_at)))
                    session.flush()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23505" and getattr(getattr(exc.orig, "diag", None), "constraint_name", None) in ("uq_users_email", "uq_users_phone_number"):
                raise ContactConflictError("Replacement contact unavailable.") from None
            raise
        except (OTPRepositoryError, OTPEligibilityError):
            raise ContactUnavailableError("Contact verification unavailable.") from None
        # Failed attempts commit before the public error is raised.
        if decision is None or not decision.verified:
            raise ContactUnavailableError("Contact verification unavailable.")
