"""FR-02: viewing and editing the authenticated user's own profile."""

from fastapi import APIRouter, Response

from app.api.dependencies import CurrentUser, DbSession, WriteUser
from app.schemas.auth import ProfilePatch, UserResponse
from app.services.auth import UserService

router = APIRouter(prefix="/users", tags=["Пользователи"])


@router.get("/me", response_model=UserResponse)
def get_profile(user: CurrentUser, response: Response) -> UserResponse:
    response.headers["Cache-Control"] = "no-store"
    return UserResponse.model_validate(user)


@router.patch("/me", response_model=UserResponse)
def update_profile(
    data: ProfilePatch, user: WriteUser, db: DbSession, response: Response
) -> UserResponse:
    response.headers["Cache-Control"] = "no-store"
    updated = UserService(db).update_profile(user, data)
    return UserResponse.model_validate(updated)
