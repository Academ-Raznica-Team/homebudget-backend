"""FR-01: account registration, login and logout."""

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import DbSession, WriteUser, require_public_json
from app.core.security import clear_session_cookies, issue_session, set_session_cookies
from app.schemas.auth import LoginRequest, LoginResponse, RegisterRequest, UserResponse
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["Авторизация"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_public_json)],
)
def register(data: RegisterRequest, db: DbSession, response: Response) -> UserResponse:
    response.headers["Cache-Control"] = "no-store"
    user = AuthService(db).register(data)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=LoginResponse,
    dependencies=[Depends(require_public_json)],
)
def login(data: LoginRequest, db: DbSession, response: Response) -> LoginResponse:
    user = AuthService(db).authenticate(data)
    tokens = issue_session(user.id)
    set_session_cookies(response, tokens)
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(
        user=UserResponse.model_validate(user),
        csrf_token=tokens.csrf_token,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: WriteUser) -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response)
    response.headers["Cache-Control"] = "no-store"
    return response
