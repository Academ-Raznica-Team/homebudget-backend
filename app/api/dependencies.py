"""Shared authentication and CSRF dependencies for future API modules."""

from typing import Annotated
from urllib.parse import urlsplit
import hmac

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ApiError
from app.core.security import AUTH_COOKIE, CSRF_COOKIE, SessionClaims, read_session, unauthorized
from app.database.session import get_db
from app.models import User
from app.repositories.users import UserRepository

DbSession = Annotated[Session, Depends(get_db)]


def require_trusted_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None:
        referer = request.headers.get("referer")
        if referer is not None:
            parts = urlsplit(referer)
            origin = f"{parts.scheme}://{parts.netloc}"
    # Non-browser clients may omit both headers. Browsers with a different
    # origin cannot use the authenticated mutation API.
    if origin is not None and origin not in settings.allowed_origins:
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Источник запроса не разрешён")


def require_public_json(request: Request) -> None:
    require_trusted_origin(request)
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type != "application/json":
        raise ApiError(415, "JSON_REQUIRED", "Запрос должен иметь формат JSON")


def get_session_claims(request: Request) -> SessionClaims:
    token = request.cookies.get(AUTH_COOKIE)
    if not token:
        raise unauthorized()
    return read_session(token)


Claims = Annotated[SessionClaims, Depends(get_session_claims)]


def get_current_user(claims: Claims, db: DbSession) -> User:
    user = UserRepository(db).get_by_id(claims.user_id)
    if user is None:
        raise unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_csrf(
    request: Request,
    claims: Claims,
    user: CurrentUser,
    csrf_header: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> User:
    require_trusted_origin(request)
    csrf_cookie = request.cookies.get(CSRF_COOKIE, "")
    expected = claims.csrf_token.encode("utf-8")
    # Constant-time comparisons with the token bound to the signed session.
    if (
        csrf_header is None
        or not csrf_cookie
        or not hmac.compare_digest(csrf_header.encode("utf-8"), expected)
        or not hmac.compare_digest(csrf_cookie.encode("utf-8"), expected)
    ):
        raise ApiError(403, "CSRF_INVALID", "Проверка безопасности запроса не пройдена")
    return user


WriteUser = Annotated[User, Depends(require_csrf)]
