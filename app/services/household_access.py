"""Central resource-level authorization for all household modules."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Household, HouseholdMember
from app.repositories.households import HouseholdRepository


@dataclass(frozen=True)
class HouseholdAccess:
    household: Household
    membership: HouseholdMember

    @property
    def role(self) -> str:
        return self.membership.role


def household_not_found() -> ApiError:
    # Do not distinguish a nonexistent household from an inaccessible one.
    return ApiError(404, "HOUSEHOLD_NOT_FOUND", "Домохозяйство не найдено")


def require_household_access(
    db: Session,
    household_id: int,
    user_id: int,
    *,
    owner_only: bool = False,
    for_update: bool = False,
) -> HouseholdAccess:
    repo = HouseholdRepository(db)
    member = repo.get_membership(household_id, user_id)
    if member is None or member.status != "ACTIVE":
        raise household_not_found()

    if owner_only and member.role != "OWNER":
        raise ApiError(403, "OWNER_REQUIRED", "Действие доступно только владельцу")

    household = repo.get_household(household_id, lock=for_update)
    if household is None:
        raise household_not_found()

    if for_update:
        # All household mutations acquire the same household lock first.
        # Re-read membership in case access was revoked while waiting.
        member = repo.get_membership(household_id, user_id)
        if member is None or member.status != "ACTIVE":
            raise household_not_found()
        if owner_only and member.role != "OWNER":
            raise ApiError(403, "OWNER_REQUIRED", "Действие доступно только владельцу")

    return HouseholdAccess(household, member)
