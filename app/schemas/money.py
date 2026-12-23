"""Cent-accurate money contracts shared by financial modules."""

from decimal import Decimal
import re
from typing import Annotated

from pydantic import BeforeValidator, Field, PlainSerializer

DECIMAL_TEXT = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,2})?\Z")


def parse_money(value: object) -> Decimal:
    # JSON clients send decimal strings, never binary floating-point numbers.
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Money must be finite")
        return value
    if not isinstance(value, str) or DECIMAL_TEXT.fullmatch(value) is None:
        raise ValueError("Money must be a nonnegative decimal string with at most two decimal places")
    return Decimal(value)


NonnegativeMoney = Annotated[
    Decimal, BeforeValidator(parse_money, json_schema_input_type=str), Field(ge=0, max_digits=14, decimal_places=2),
]
PositiveMoney = Annotated[
    Decimal, BeforeValidator(parse_money, json_schema_input_type=str), Field(gt=0, max_digits=14, decimal_places=2),
]

# Aggregate balances may exceed the magnitude of an individual NUMERIC(14,2) entry.
MoneyOut = Annotated[
    Decimal, PlainSerializer(lambda value: format(value, ".2f"), return_type=str, when_used="json"),
]
