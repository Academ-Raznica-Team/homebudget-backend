"""Public request/response contracts; hashes and passwords are never returned."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    email: EmailStr | None = None
    current_password: SecretStr | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_fields(self) -> "ProfilePatch":
        if self.name is None and self.email is None:
            raise ValueError("At least one profile field is required")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Name cannot be null")
        if "email" in self.model_fields_set and self.email is None:
            raise ValueError("Email cannot be null")
        return self


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: EmailStr
    created_at: datetime


class LoginResponse(BaseModel):
    user: UserResponse
    csrf_token: str
