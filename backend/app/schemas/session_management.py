"""Public session metadata. Never include authentication credentials."""
from pydantic import UUID4, AwareDatetime, StrictBool
from .auth import AuthSchema


class ActiveSession(AuthSchema):
    session_id: UUID4
    created_at: AwareDatetime
    expires_at: AwareDatetime
    remember_me: StrictBool
    is_current: StrictBool


class ActiveSessionList(AuthSchema):
    items: list[ActiveSession]
    limit: int
    offset: int
    has_more: StrictBool
