from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.modules.pricing.money import decimal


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


def _require_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise ValueError(f"{name} deve ser Decimal.")
    return decimal(value)


@dataclass(frozen=True, slots=True)
class FeeBand:
    minimum_price: Decimal
    maximum_price: Decimal | None
    commission_percent: Decimal
    fixed_fee: Decimal

    def __post_init__(self) -> None:
        minimum = _require_decimal(self.minimum_price, "minimum_price")
        _require_decimal(self.commission_percent, "commission_percent")
        _require_decimal(self.fixed_fee, "fixed_fee")

        if self.maximum_price is not None:
            maximum = _require_decimal(
                self.maximum_price,
                "maximum_price",
            )
            if maximum <= minimum:
                raise ValueError(
                    "O limite máximo deve ser maior que o mínimo."
                )


@dataclass(frozen=True, slots=True)
class FeeProfile:
    bands: tuple[FeeBand, ...]
    mandatory_percent: Decimal = Decimal(0)
    mandatory_fixed_fee: Decimal = Decimal(0)
    mandatory_percent_cap: Decimal | None = None

    def __post_init__(self) -> None:
        required_rate = _require_decimal(
            self.mandatory_percent,
            "mandatory_percent",
        )
        _require_decimal(
            self.mandatory_fixed_fee,
            "mandatory_fixed_fee",
        )
        if self.mandatory_percent_cap is not None:
            _require_decimal(
                self.mandatory_percent_cap,
                "mandatory_percent_cap",
            )

        if not isinstance(self.bands, tuple) or any(
            not isinstance(band, FeeBand)
            for band in self.bands
        ):
            raise ValueError("Faixas comerciais devem ser uma tupla de FeeBand.")
        if not self.bands:
            raise ValueError("Perfil sem faixas de taxas.")

        ordered = tuple(
            sorted(self.bands, key=lambda band: band.minimum_price)
        )
        if ordered[0].minimum_price != 0:
            raise ValueError("Faixas devem começar em zero.")

        for index, band in enumerate(ordered):
            if band.commission_percent + required_rate >= 100:
                raise ValueError(
                    "Taxas percentuais combinadas devem ser menores que 100%."
                )

            last = index == len(ordered) - 1
            upper = band.maximum_price
            if last != (upper is None):
                raise ValueError(
                    "A última faixa deve ser aberta e as anteriores limitadas."
                )

            if upper is not None:
                next_band = ordered[index + 1]
                if upper != next_band.minimum_price:
                    raise ValueError(
                        "Faixas devem ser contíguas e crescentes."
                    )

        object.__setattr__(self, "bands", ordered)


@dataclass(frozen=True, slots=True)
class ConditionalExpense:
    name: str
    percent: Decimal = Decimal(0)
    fixed_amount: Decimal = Decimal(0)
    percent_cap: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise ValueError("Nome da despesa deve ser texto.")
        _require_decimal(self.percent, "percent")
        _require_decimal(self.fixed_amount, "fixed_amount")
        if self.percent_cap is not None:
            _require_decimal(self.percent_cap, "percent_cap")