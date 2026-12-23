"""Queries for household resources. Services control transaction boundaries."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Household, HouseholdMember, Invitation, User


class HouseholdRepository:
    def __init__(self, db: Session):
        self.db = db

    def add_household(self, household: Household) -> None:
        self.db.add(household)

    def add_member(self, member: HouseholdMember) -> None:
        self.db.add(member)

    def delete_household(self, household: Household) -> None:
        self.db.delete(household)

    def get_household(self, household_id: int, *, lock: bool = False) -> Household | None:
        query = select(Household).where(Household.id == household_id)
        if lock:
            query = query.with_for_update()
        return self.db.scalar(query.execution_options(populate_existing=True))

    def get_membership(self, household_id: int, user_id: int) -> HouseholdMember | None:
        return self.db.scalar(
            select(HouseholdMember)
            .where(
                HouseholdMember.household_id == household_id,
                HouseholdMember.user_id == user_id,
            )
            .execution_options(populate_existing=True)
        )

    def get_member(self, household_id: int, member_id: int) -> HouseholdMember | None:
        return self.db.scalar(
            select(HouseholdMember)
            .where(
                HouseholdMember.household_id == household_id,
                HouseholdMember.id == member_id,
                HouseholdMember.status == "ACTIVE",
            )
            .execution_options(populate_existing=True)
        )

    def list_for_user(self, user_id: int):
        return self.db.execute(
            select(Household, HouseholdMember.role)
            .join(HouseholdMember, HouseholdMember.household_id == Household.id)
            .where(
                HouseholdMember.user_id == user_id,
                HouseholdMember.status == "ACTIVE",
            )
            .order_by(Household.id)
        ).all()

    def list_active_members(self, household_id: int):
        return self.db.execute(
            select(HouseholdMember, User)
            .join(User, User.id == HouseholdMember.user_id)
            .where(
                HouseholdMember.household_id == household_id,
                HouseholdMember.status == "ACTIVE",
            )
            .order_by(HouseholdMember.id)
        ).all()


class InvitationRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, invitation: Invitation) -> None:
        self.db.add(invitation)

    def get_for_recipient(self, invitation_id: int, user_id: int) -> Invitation | None:
        return self.db.scalar(
            select(Invitation)
            .where(Invitation.id == invitation_id, Invitation.user_id == user_id)
            .execution_options(populate_existing=True)
        )

    def get_pending(self, household_id: int, user_id: int) -> Invitation | None:
        return self.db.scalar(
            select(Invitation)
            .where(
                Invitation.household_id == household_id,
                Invitation.user_id == user_id,
                Invitation.status == "PENDING",
            )
            .execution_options(populate_existing=True)
        )

    def list_for_recipient(self, user_id: int):
        return self.db.execute(
            select(Invitation, Household.name)
            .join(Household, Household.id == Invitation.household_id)
            .where(Invitation.user_id == user_id)
            .order_by(Invitation.id.desc())
        ).all()
