"""Password hashing, signed session tokens and cookie transport."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import secrets

import jwt
from pwdlib import PasswordHash
from starlette.responses import Response

from app.core.config import settings
from app.core.errors import ApiError

AUTH_COOKIE = "homebudget_session"
CSRF_COOKIE = "homebudget_csrf"
AUTH_COOKIE_PATH = "/api/v1"
ALGORITHM = "HS256"
ISSUER = "homebudget"
AUDIENCE = "homebudget-web"

password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hash.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return password_hash.verify(password, encoded)


def unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Необходимо войти в систему")


@dataclass(frozen=True)
class SessionClaims:
    user_id: int
    csrf_token: str


@dataclass(frozen=True)
class SessionTokens:
    access_token: str
    csrf_token: str


def issue_session(user_id: int) -> SessionTokens:
    now = datetime.now(timezone.utc)
    csrf_token = secrets.token_urlsafe(32)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_ttl_minutes),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "jti": secrets.token_urlsafe(24),
        "csrf": csrf_token,
    }
    access_token = jwt.encode(
        payload, settings.jwt_secret_key.get_secret_value(), algorithm=ALGORITHM
    )
    return SessionTokens(access_token, csrf_token)


def read_session(token: str) -> SessionClaims:
    try:
        # The algorithm is fixed by the server, not taken from the token.
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["sub", "iat", "exp", "iss", "aud", "jti", "csrf"]},
        )
        user_id = int(payload["sub"])
        csrf_token = payload["csrf"]
        if user_id <= 0 or not isinstance(csrf_token, str) or not csrf_token:
            raise ValueError("Invalid session claims")
        return SessionClaims(user_id, csrf_token)
    except (jwt.InvalidTokenError, TypeError, ValueError, KeyError) as exc:
        raise unauthorized() from exc


def set_session_cookies(response: Response, tokens: SessionTokens) -> None:
    max_age = settings.jwt_ttl_minutes * 60
    response.set_cookie(
        key=AUTH_COOKIE,
        value=tokens.access_token,
        max_age=max_age,
        path=AUTH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    # The UI may read only the CSRF cookie; it cannot read the JWT cookie.
    response.set_cookie(
        key=CSRF_COOKIE,
        value=tokens.csrf_token,
        max_age=max_age,
        path="/",
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(
        AUTH_COOKIE,
        path=AUTH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.delete_cookie(
        CSRF_COOKIE,
        path="/",
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
    )
