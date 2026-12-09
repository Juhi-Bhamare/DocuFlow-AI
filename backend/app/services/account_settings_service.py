"""Authenticated preferences and password-confirmed account deletion."""
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from backend.app.db.model_registry import User, Document, DocumentReviewRecord, UserPreferences
from .access_token_service import InvalidAccessToken

class AccountDeletionBlocked(RuntimeError):
    """Account still has business data protected by ownership constraints."""

class AccountSettingsService:
    def __init__(self, database, credentials, access, session_guard):
        self.database = database
        self.credentials = credentials
        self.access = access
        self.session_guard = session_guard

    @staticmethod
    def _response(row):
        if row is None:
            return dict(theme="system", answer_language="auto", updated_at=None)
        return dict(theme=row.theme, answer_language=row.answer_language, updated_at=row.updated_at)

    def get_preferences(self, access_token):
        with self.database.transaction() as session:
            user, _, _ = self.session_guard._require_active_session(session, access_token)
            return self._response(session.get(UserPreferences, user.id))

    def update_preferences(self, access_token, *, theme, answer_language):
        if theme not in ("system", "light", "dark") or answer_language not in ("auto", "en", "hi", "mr"):
            raise ValueError("Invalid preferences.")
        with self.database.transaction() as session:
            user, _, now = self.session_guard._require_active_session(session, access_token)
            row = session.get(UserPreferences, user.id)
            if row is None:
                row = UserPreferences(user_id=user.id, theme=theme, answer_language=answer_language, updated_at=now)
                session.add(row)
            elif (row.theme, row.answer_language) != (theme, answer_language):
                row.theme = theme
                row.answer_language = answer_language
                row.updated_at = now
            session.flush()
            return self._response(row)

    def delete_account(self, *, access_token, current_password, client_ip):
        principal = self.access.authenticate(access_token)
        with self.database.transaction() as session:
            email = session.execute(select(User.email).where(User.id == principal.user_id)).scalar_one_or_none()
        if email is None:
            raise InvalidAccessToken("Invalid or expired access token.")
        # Uses the existing persistent login quotas and Argon2 verification.
        proof = self.credentials.authenticate(email=email, password=current_password, client_ip=client_ip)
        if proof.user_id != principal.user_id:
            raise InvalidAccessToken("Invalid or expired access token.")
        try:
            with self.database.transaction() as session:
                session.execute(text("SET LOCAL lock_timeout = '5s'"))
                session.execute(text("SET LOCAL statement_timeout = '30s'"))
                user = self.credentials.lock_verified_user(session, proof)
                owner, _, _ = self.session_guard._require_active_session(session, access_token)
                if owner.id != user.id or user.id != principal.user_id:
                    raise InvalidAccessToken("Invalid or expired access token.")
                # Never silently delete document metadata while leaving PDFs on disk.
                # The FK restrictions also catch concurrent business record inserts.
                if (session.execute(select(Document.id).where(Document.user_id == user.id).limit(1)).scalar_one_or_none() is not None
                    or session.execute(select(DocumentReviewRecord.document_id).where(DocumentReviewRecord.reviewer_id == user.id).limit(1)).scalar_one_or_none() is not None):
                    raise AccountDeletionBlocked("Remove owned documents and resolve review records first.")
                session.delete(user)
                session.flush()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23503":
                raise AccountDeletionBlocked("Account has dependent records.") from None
            raise
