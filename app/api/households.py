"""Routes for households, members and owner-issued invitations."""

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.households import (
    DefaultsResponse, HouseholdCreate, HouseholdPatch, HouseholdResponse,
    InvitationCreate, InvitationResponse, MemberResponse,
)
from app.services.households import HouseholdService, InvitationService

router = APIRouter(prefix="/households", tags=["Домохозяйства"])


@router.get("", response_model=list[HouseholdResponse])
def list_households(user: CurrentUser, db: DbSession):
    return HouseholdService(db).list(user.id)


@router.post("", response_model=HouseholdResponse, status_code=status.HTTP_201_CREATED)
def create_household(data: HouseholdCreate, user: WriteUser, db: DbSession):
    return HouseholdService(db).create(user.id, data.name, with_defaults=data.with_defaults)


@router.post("/{household_id}/defaults", response_model=DefaultsResponse)
def add_defaults(household_id: int, user: WriteUser, db: DbSession):
    return HouseholdService(db).add_defaults(household_id, user.id)


@router.get("/{household_id}", response_model=HouseholdResponse)
def get_household(household_id: int, user: CurrentUser, db: DbSession):
    return HouseholdService(db).get(household_id, user.id)


@router.patch("/{household_id}", response_model=HouseholdResponse)
def update_household(household_id: int, data: HouseholdPatch, user: WriteUser, db: DbSession):
    return HouseholdService(db).update(household_id, user.id, data.name)


@router.delete("/{household_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_household(household_id: int, user: WriteUser, db: DbSession) -> Response:
    HouseholdService(db).delete(household_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{household_id}/members", response_model=list[MemberResponse])
def list_members(household_id: int, user: CurrentUser, db: DbSession):
    return HouseholdService(db).list_members(household_id, user.id)


# Register the static /me route before the parameterized /{member_id} route.
@router.delete("/{household_id}/members/me", status_code=status.HTTP_204_NO_CONTENT)
def leave_household(household_id: int, user: WriteUser, db: DbSession) -> Response:
    HouseholdService(db).leave(household_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{household_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(household_id: int, member_id: int, user: WriteUser, db: DbSession) -> Response:
    HouseholdService(db).remove_member(household_id, user.id, member_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{household_id}/invitations", response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def invite_member(household_id: int, data: InvitationCreate, user: WriteUser, db: DbSession):
    return InvitationService(db).create(household_id, user.id, data.email)
