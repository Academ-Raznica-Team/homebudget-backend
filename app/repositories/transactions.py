"""Transaction queries. Always scope queries to the selected household."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models import Account, Category, Counterparty, Transaction


@dataclass(frozen=True)
class TransactionFilter:
    date_from: date | None = None
    date_to: date | None = None
    account_id: int | None = None
    category_id: int | None = None
    type: str | None = None
    counterparty_id: int | None = None
    search: str | None = None


class TransactionRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, household_id: int, transaction_id: int) -> Transaction | None:
        return self.db.scalar(
            select(Transaction)
            .where(Transaction.household_id == household_id, Transaction.id == transaction_id)
            .execution_options(populate_existing=True)
        )

    def save(self, transaction: Transaction) -> None:
        self.db.add(transaction)

    def delete(self, transaction: Transaction) -> None:
        self.db.delete(transaction)

    def lock_accounts(self, household_id: int, account_ids: set[int]) -> list[Account]:
        return list(self.db.scalars(
            select(Account)
            .where(Account.household_id == household_id, Account.id.in_(sorted(account_ids)))
            .order_by(Account.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ))

    def filtered_query(self, household_id: int, filters: TransactionFilter):
        query = select(Transaction).where(Transaction.household_id == household_id)
        if filters.date_from is not None:
            query = query.where(Transaction.date >= filters.date_from)
        if filters.date_to is not None:
            query = query.where(Transaction.date <= filters.date_to)
        if filters.account_id is not None:
            query = query.where(or_(
                Transaction.account_id == filters.account_id,
                Transaction.destination_account_id == filters.account_id,
            ))
        if filters.category_id is not None:
            query = query.where(Transaction.category_id == filters.category_id)
        if filters.type is not None:
            query = query.where(Transaction.type == filters.type)
        if filters.counterparty_id is not None:
            query = query.where(Transaction.counterparty_id == filters.counterparty_id)

        search = (filters.search or "").strip()
        if search:
            source = aliased(Account)
            destination = aliased(Account)
            query = (
                query.join(source, source.id == Transaction.account_id)
                .outerjoin(destination, destination.id == Transaction.destination_account_id)
                .outerjoin(Category, Category.id == Transaction.category_id)
                .outerjoin(Counterparty, Counterparty.id == Transaction.counterparty_id)
            )
            # Treat wildcard characters literally, not as user-controlled SQL LIKE patterns.
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            query = query.where(or_(
                Transaction.comment.ilike(pattern, escape="\\"),
                source.name.ilike(pattern, escape="\\"),
                destination.name.ilike(pattern, escape="\\"),
                Category.name.ilike(pattern, escape="\\"),
                Counterparty.name.ilike(pattern, escape="\\"),
            ))
        return query

    @staticmethod
    def ordered(query, sort_by: str, sort_order: str):
        columns = {"date": Transaction.date, "amount": Transaction.amount, "id": Transaction.id}
        column = columns[sort_by]
        direction = column.asc() if sort_order == "asc" else column.desc()
        secondary = Transaction.id.asc() if sort_order == "asc" else Transaction.id.desc()
        return query.order_by(direction) if sort_by == "id" else query.order_by(direction, secondary)

    def page(
        self, household_id: int, filters: TransactionFilter, *,
        sort_by: str, sort_order: str, limit: int, offset: int,
    ) -> tuple[list[Transaction], int]:
        query = self.filtered_query(household_id, filters)
        total = self.db.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = list(self.db.scalars(
            self.ordered(query, sort_by, sort_order).limit(limit).offset(offset)
        ))
        return rows, total
