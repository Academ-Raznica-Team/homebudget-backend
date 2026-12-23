"""Standard editable starter resources for Russian-language households."""
STARTER_ACCOUNTS = (
    ("Наличные", "CASH"),
    ("Банковская карта", "CARD"),
    ("Накопления", "SAVINGS"),
)

STARTER_CATEGORIES = (
    ("Зарплата", "INCOME"), ("Подработка", "INCOME"),
    ("Подарки", "INCOME"), ("Прочие доходы", "INCOME"),
    ("Продукты", "EXPENSE"), ("Кафе и рестораны", "EXPENSE"),
    ("Транспорт", "EXPENSE"), ("Жильё и ЖКХ", "EXPENSE"),
    ("Связь и интернет", "EXPENSE"), ("Здоровье", "EXPENSE"),
    ("Одежда и обувь", "EXPENSE"), ("Образование", "EXPENSE"),
    ("Развлечения", "EXPENSE"), ("Дом и быт", "EXPENSE"),
    ("Подписки", "EXPENSE"), ("Прочие расходы", "EXPENSE"),
)


def missing_accounts(existing: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """One starter account per missing type; do not renew archived or renamed accounts."""
    names = {name.casefold() for name, _ in existing}
    kinds = {kind for _, kind in existing}
    return [(name, kind) for name, kind in STARTER_ACCOUNTS
            if name.casefold() not in names and kind not in kinds]


def missing_categories(existing: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Match category identity by type and case-insensitive name, including archives."""
    keys = {(name.casefold(), kind) for name, kind in existing}
    return [(name, kind) for name, kind in STARTER_CATEGORIES
            if (name.casefold(), kind) not in keys]
