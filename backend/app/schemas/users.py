import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class RegisterRequest(BaseModel):
    email: Annotated[EmailStr, Field(max_length=320)]
    password: str = Field(min_length=8, max_length=128)
    display_name: DisplayName | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    # No minimum: a too-short password just gets the usual 401. The maximum matches
    # registration, so no stored password is longer, and it caps the hashing work.
    password: str = Field(max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str | None
    created_at: datetime
