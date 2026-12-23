"""Public contracts for households, membership and invitations."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints

HouseholdName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Role = Literal["OWNER", "MEMBER"]
InvitationStatus = Literal["PENDING", "ACCEPTED", "DECLINED", "EXPIRED"]


class HouseholdCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: HouseholdName
    with_defaults: bool = False


class DefaultsResponse(BaseModel):
    accounts_added: int
    categories_added: int


class HouseholdPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: HouseholdName


class HouseholdResponse(BaseModel):
    id: int
    name: str
    created_at: datetime
    role: Role


class MemberResponse(BaseModel):
    id: int
    user_id: int
    name: str
    email: EmailStr
    role: Role
    status: Literal["ACTIVE", "INACTIVE"]
    joined_at: datetime


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class InvitationResponse(BaseModel):
    id: int
    household_id: int
    household_name: str
    user_id: int
    status: InvitationStatus
    expires_at: datetime
