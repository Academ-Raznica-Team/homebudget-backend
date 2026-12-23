"""Household lifecycle, member management and invitations (FR-03)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.domain.defaults import missing_accounts, missing_categories
from app.models import Account, Category, Household, HouseholdMember, Invitation
from app.repositories.households import HouseholdRepository, InvitationRepository
from app.repositories.ledger import LedgerRepository
from app.repositories.users import UserRepository
from app.schemas.households import DefaultsResponse, HouseholdResponse, InvitationResponse, MemberResponse
from app.services.auth import normalize_email
from app.services.household_access import require_household_access


def as_household(household: Household, role: str) -> HouseholdResponse:
    return HouseholdResponse(
        id=household.id,
        name=household.name,
        created_at=household.created_at,
        role=role,
    )


def as_invitation(invitation: Invitation, household_name: str) -> InvitationResponse:
    status = invitation.status
    # Expiration is visible immediately even if no write has persisted the
    # EXPIRED marker yet; a GET request does not mutate data.
    if status == "PENDING" and invitation.expires_at <= datetime.now(timezone.utc):
        status = "EXPIRED"
    return InvitationResponse(
        id=invitation.id,
        household_id=invitation.household_id,
        household_name=household_name,
        user_id=invitation.user_id,
        status=status,
        expires_at=invitation.expires_at,
    )


class HouseholdService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = HouseholdRepository(db)
        self.ledger = LedgerRepository(db)

    def _stage_defaults(self, household_id: int) -> DefaultsResponse:
        accounts = missing_accounts([(row.name, row.type) for row in self.ledger.list(Account, household_id)])
        categories = missing_categories([(row.name, row.type) for row in self.ledger.list(Category, household_id)])
        self.db.add_all([Account(household_id=household_id, name=name, type=kind,
                                 initial_balance=Decimal('0.00'), is_archived=False)
                         for name, kind in accounts])
        self.db.add_all([Category(household_id=household_id, name=name, type=kind, is_archived=False)
                         for name, kind in categories])
        return DefaultsResponse(accounts_added=len(accounts), categories_added=len(categories))

    def add_defaults(self, household_id: int, user_id: int) -> DefaultsResponse:
        require_household_access(self.db, household_id, user_id, owner_only=True, for_update=True)
        result = self._stage_defaults(household_id)
        self.db.commit()
        return result

    def create(self, user_id: int, name: str, *, with_defaults: bool = False) -> HouseholdResponse:
        household = Household(name=name)
        self.repo.add_household(household)
        self.db.flush()
        owner = HouseholdMember(
            household_id=household.id, user_id=user_id, role="OWNER", status="ACTIVE"
        )
        self.repo.add_member(owner)
        if with_defaults:
            self._stage_defaults(household.id)
        self.db.commit()
        self.db.refresh(household)
        return as_household(household, "OWNER")

    def list(self, user_id: int) -> list[HouseholdResponse]:
        return [as_household(household, role) for household, role in self.repo.list_for_user(user_id)]

    def get(self, household_id: int, user_id: int) -> HouseholdResponse:
        access = require_household_access(self.db, household_id, user_id)
        return as_household(access.household, access.role)

    def update(self, household_id: int, user_id: int, name: str) -> HouseholdResponse:
        access = require_household_access(
            self.db, household_id, user_id, owner_only=True, for_update=True
        )
        access.household.name = name
        self.db.commit()
        self.db.refresh(access.household)
        return as_household(access.household, access.role)

    def delete(self, household_id: int, user_id: int) -> None:
        access = require_household_access(
            self.db, household_id, user_id, owner_only=True, for_update=True
        )
        # PostgreSQL cascades the deletion across the household's own resources.
        self.repo.delete_household(access.household)
        self.db.commit()

    def list_members(self, household_id: int, user_id: int) -> list[MemberResponse]:
        require_household_access(self.db, household_id, user_id)
        return [
            MemberResponse(
                id=member.id, user_id=member.user_id, name=user.name, email=user.email,
                role=member.role, status=member.status, joined_at=member.joined_at,
            )
            for member, user in self.repo.list_active_members(household_id)
        ]

    def remove_member(self, household_id: int, user_id: int, member_id: int) -> None:
        require_household_access(
            self.db, household_id, user_id, owner_only=True, for_update=True
        )
        member = self.repo.get_member(household_id, member_id)
        if member is None:
            raise ApiError(404, "MEMBER_NOT_FOUND", "Участник не найден")
        if member.role == "OWNER":
            raise ApiError(409, "OWNER_CANNOT_LEAVE", "Владельца нельзя исключить")
        # Retain this record because historical transactions refer to membership.
        member.status = "INACTIVE"
        self.db.commit()

    def leave(self, household_id: int, user_id: int) -> None:
        access = require_household_access(self.db, household_id, user_id, for_update=True)
        if access.role == "OWNER":
            raise ApiError(
                409, "OWNER_CANNOT_LEAVE", "Владелец не может покинуть домохозяйство"
            )
        access.membership.status = "INACTIVE"
        self.db.commit()


class InvitationService:
    VALIDITY_DAYS = 7

    def __init__(self, db: Session):
        self.db = db
        self.repo = InvitationRepository(db)
        self.households = HouseholdRepository(db)
        self.users = UserRepository(db)

    def create(self, household_id: int, owner_id: int, email: str) -> InvitationResponse:
        access = require_household_access(
            self.db, household_id, owner_id, owner_only=True, for_update=True
        )
        user = self.users.get_by_email(normalize_email(email))
        if user is None:
            raise ApiError(404, "USER_NOT_FOUND", "Зарегистрированный пользователь не найден")

        membership = self.households.get_membership(household_id, user.id)
        if membership is not None and membership.status == "ACTIVE":
            raise ApiError(409, "ALREADY_MEMBER", "Пользователь уже состоит в домохозяйстве")

        now = datetime.now(timezone.utc)
        pending = self.repo.get_pending(household_id, user.id)
        if pending is not None:
            if pending.expires_at > now:
                raise ApiError(409, "INVITATION_EXISTS", "Приглашение уже отправлено")
            pending.status = "EXPIRED"
            # Free the partial unique index before inserting the new PENDING row.
            self.db.flush()

        invitation = Invitation(
            household_id=household_id,
            user_id=user.id,
            status="PENDING",
            expires_at=now + timedelta(days=self.VALIDITY_DAYS),
        )
        self.repo.add(invitation)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise ApiError(409, "INVITATION_EXISTS", "Приглашение уже отправлено") from exc
            raise
        self.db.refresh(invitation)
        return as_invitation(invitation, access.household.name)

    def list(self, user_id: int) -> list[InvitationResponse]:
        return [
            as_invitation(invitation, household_name)
            for invitation, household_name in self.repo.list_for_recipient(user_id)
        ]

    def _lock_pending(
        self, invitation_id: int, user_id: int
    ) -> tuple[Invitation, Household]:
        invitation = self.repo.get_for_recipient(invitation_id, user_id)
        if invitation is None:
            raise ApiError(404, "INVITATION_NOT_FOUND", "Приглашение не найдено")

        # Use the same lock order as membership and invitation creation.
        household = self.households.get_household(invitation.household_id, lock=True)
        if household is None:
            raise ApiError(404, "INVITATION_NOT_FOUND", "Приглашение не найдено")
        invitation = self.repo.get_for_recipient(invitation_id, user_id)
        if invitation is None:
            raise ApiError(404, "INVITATION_NOT_FOUND", "Приглашение не найдено")
        if invitation.status == "EXPIRED" or (
            invitation.status == "PENDING"
            and invitation.expires_at <= datetime.now(timezone.utc)
        ):
            if invitation.status != "EXPIRED":
                invitation.status = "EXPIRED"
                self.db.commit()
            raise ApiError(409, "INVITATION_EXPIRED", "Срок приглашения истёк")
        if invitation.status != "PENDING":
            raise ApiError(409, "INVITATION_ALREADY_HANDLED", "Приглашение уже обработано")

        return invitation, household

    def accept(self, invitation_id: int, user_id: int) -> HouseholdResponse:
        invitation, household = self._lock_pending(invitation_id, user_id)
        member = self.households.get_membership(household.id, user_id)
        if member is None:
            self.households.add_member(HouseholdMember(
                household_id=household.id,
                user_id=user_id,
                role="MEMBER",
                status="ACTIVE",
            ))
        else:
            if member.status == "ACTIVE":
                raise ApiError(409, "ALREADY_MEMBER", "Пользователь уже состоит в домохозяйстве")
            member.role = "MEMBER"
            member.status = "ACTIVE"
            member.joined_at = datetime.now(timezone.utc)

        invitation.status = "ACCEPTED"
        self.db.commit()
        return as_household(household, "MEMBER")

    def decline(self, invitation_id: int, user_id: int) -> None:
        invitation, _ = self._lock_pending(invitation_id, user_id)
        invitation.status = "DECLINED"
        self.db.commit()
