from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("display_name", mode="before")
    @classmethod
    def nonempty_name(cls, value: str | None) -> str | None:
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError("Display name cannot be empty")
        return value.strip() if value is not None else None

    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    avatar_color: Color | None = None


LookupText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
UserId = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class ContactCreate(BaseModel):
    user_id: UserId | None = None
    identifier: LookupText | None = None
    phone_number: LookupText | None = None
    username: LookupText | None = None
    nickname: str | None = Field(default=None, max_length=60)


class DirectCreate(BaseModel):
    user_id: str


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    member_ids: list[str] = Field(min_length=1, max_length=50)


class MemberCreate(BaseModel):
    user_id: UserId | None = None
    identifier: LookupText | None = None
    user_ids: list[UserId] = Field(default_factory=list, max_length=50)
    identifiers: list[LookupText] = Field(default_factory=list, max_length=50)
    save_to_contacts: bool = False


class MemberRoleUpdate(BaseModel):
    role: Literal["admin", "member"]


class MessageSend(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["message:send"]
    conversation_id: str
    content: str = Field(min_length=1, max_length=4000)
    client_temp_id: str | None = Field(default=None, min_length=1, max_length=100)
    reply_to_message_id: str | None = Field(default=None, min_length=1, max_length=36)

    @field_validator("content", "conversation_id", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value


class ReactionUpdate(BaseModel):
    emoji: str


class TimerUpdate(BaseModel):
    timer_seconds: int | None = Field(strict=True)


Pin = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00]+$"
    ),
]


class DemoPhone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_number: str = Field(pattern=r"^\+[1-9][0-9]{7,14}$")


class DemoOTP(DemoPhone):
    username: str | None = Field(default=None, pattern=r"^[a-z0-9_]{3,32}$")
    display_name: Name | None = None
    code: str = Field(pattern=r"^[0-9]{6}$")


class DemoPINProof(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge: str = Field(max_length=2048)
    pin: Pin


class ProfileComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str | None = Field(default=None, pattern=r"^[a-z0-9_]{3,32}$")
    profile_token: str = Field(max_length=2048)
    display_name: Name
    avatar_color: Color = "#2C6BED"


class PinChange(BaseModel):
    pin: Pin
    current_pin: Pin | None = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=256)
