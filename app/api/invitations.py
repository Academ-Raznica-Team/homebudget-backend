"""Recipient-side invitation routes."""

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.households import HouseholdResponse, InvitationResponse
from app.services.households import InvitationService

router = APIRouter(prefix="/invitations", tags=["Приглашения"])


@router.get("", response_model=list[InvitationResponse])
def list_invitations(user: CurrentUser, db: DbSession):
    return InvitationService(db).list(user.id)


@router.post("/{invitation_id}/accept", response_model=HouseholdResponse)
def accept_invitation(invitation_id: int, user: WriteUser, db: DbSession):
    return InvitationService(db).accept(invitation_id, user.id)


@router.post("/{invitation_id}/decline", status_code=status.HTTP_204_NO_CONTENT)
def decline_invitation(invitation_id: int, user: WriteUser, db: DbSession) -> Response:
    InvitationService(db).decline(invitation_id, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
