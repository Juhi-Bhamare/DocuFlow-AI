"""Account preference and deletion API contracts."""
from typing import Literal
from pydantic import AwareDatetime, Field
from .auth import AuthSchema, PasswordInput

Theme = Literal["system", "light", "dark"]
AnswerLanguage = Literal["auto", "en", "hi", "mr"]

class PreferencesUpdate(AuthSchema):
    theme: Theme
    answer_language: AnswerLanguage

class PreferencesResponse(PreferencesUpdate):
    updated_at: AwareDatetime | None

class AccountDeletionRequest(AuthSchema):
    current_password: PasswordInput = Field(repr=False)
    confirmation: Literal["DELETE MY ACCOUNT"]
