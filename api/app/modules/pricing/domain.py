from dataclasses import dataclass
from decimal import Decimal
from typing import Literal


RoundingPolicy = Literal[
    "none",
    "integer",
    "ending_90",
    "ending_99",
]

StrategyKey = Literal[
    "markup_percent",
    "target_margin",
    "margin_fees",
    "markup_fees",
    "cost_multiplier",
    "fixed_addition",
]

CommercialStrategy = Literal[
    "margin_fees",
    "markup_fees",
]

FeeSource = Literal["manual", "profile"]

GoalType = Literal["fixed", "markup_percent"]


@dataclass(frozen=True, slots=True)
class FeeBand:
    minimum_price: Decimal
    maximum_price: Decimal | None
    commission_percent: Decimal
    fixed_fee: Decimal


@dataclass(frozen=True, slots=True)
class FeeProfile:
    bands: tuple[FeeBand, ...]
    mandatory_percent: Decimal = Decimal(0)
    mandatory_fixed_fee: Decimal = Decimal(0)
    mandatory_percent_cap: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ConditionalExpense:
    name: str
    percent: Decimal = Decimal(0)
    fixed_amount: Decimal = Decimal(0)
    percent_cap: Decimal | None = None