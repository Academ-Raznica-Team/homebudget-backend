"""Registration, credential verification and profile updates."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import DUMMY_PASSWORD_HASH, hash_password, verify_password
from app.models import User
from app.repositories.users import UserRepository
from app.schemas.auth import LoginRequest, ProfilePatch, RegisterRequest


def normalize_email(email: str) -> str:
    return str(email).strip().lower()


def email_conflict() -> ApiError:
    return ApiError(409, "EMAIL_ALREADY_EXISTS", "Этот адрес электронной почты уже используется")


def commit_user_change(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        # The unique constraint also handles concurrent registrations/updates.
        db.rollback()
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise email_conflict() from exc
        raise


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)

    def register(self, data: RegisterRequest) -> User:
        email = normalize_email(data.email)
        if self.users.get_by_email(email) is not None:
            raise email_conflict()

        user = User(
            name=data.name,
            email=email,
            password_hash=hash_password(data.password.get_secret_value()),
        )
        self.users.add(user)
        commit_user_change(self.db)
        self.db.refresh(user)
        return user

    def authenticate(self, data: LoginRequest) -> User:
        user = self.users.get_by_email(normalize_email(data.email))
        encoded = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        # A missing user still incurs a real hash verification.
        valid = verify_password(data.password.get_secret_value(), encoded)
        if user is None or not valid:
            raise ApiError(401, "INVALID_CREDENTIALS", "Неверная почта или пароль")
        return user


class UserService:
    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)

    def update_profile(self, user: User, data: ProfilePatch) -> User:
        if data.email is not None:
            email = normalize_email(data.email)
            if email != user.email:
                # A session alone must not be sufficient to change the login address.
                if data.current_password is None or not verify_password(
                    data.current_password.get_secret_value(), user.password_hash
                ):
                    raise ApiError(
                        403, "PASSWORD_REQUIRED", "Для изменения почты укажите текущий пароль"
                    )
                existing = self.users.get_by_email(email)
                if existing is not None and existing.id != user.id:
                    raise email_conflict()
                user.email = email

        if data.name is not None:
            user.name = data.name

        commit_user_change(self.db)
        self.db.refresh(user)
        return user
