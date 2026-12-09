from typing import Literal, Annotated
from pydantic import Field, StringConstraints, UUID4, AwareDatetime
from .auth import AuthSchema, PasswordInput, OTPInput

class ContactChangeRequest(AuthSchema):
    kind: Literal["email", "phone"]
    destination: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=1024)] = Field(repr=False)
    current_password: PasswordInput = Field(repr=False)

class ContactChangeVerify(ContactChangeRequest):
    challenge_id: UUID4
    code: OTPInput = Field(repr=False)

class ContactChangeResponse(AuthSchema):
    challenge_id: UUID4
    expires_at: AwareDatetime
    channel: Literal["email", "sms"]
