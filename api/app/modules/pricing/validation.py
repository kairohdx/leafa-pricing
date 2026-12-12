from collections.abc import Mapping
from collections.abc import Sequence
from decimal import Decimal
from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
    FeeProfile,
)
from app.modules.pricing.money import decimal



def parse_fee_band(data: Mapping[str, object]) -> FeeBand:
    maximum = data["maximum_price"]

    return FeeBand(
        minimum_price=decimal(data["minimum_price"]),
        maximum_price=(
            decimal(maximum) if maximum is not None else None
        ),
        commission_percent=decimal(data["commission_percent"]),
        fixed_fee=decimal(data["fixed_fee"]),
    )


def parse_conditional_expense(
    data: Mapping[str, object],
) -> ConditionalExpense:
    cap = data.get("percent_cap")

    return ConditionalExpense(
        name=str(data.get("name")),
        percent=decimal(data.get("percent", 0)),
        fixed_amount=decimal(data.get("fixed_amount", 0)),
        percent_cap=decimal(cap) if cap is not None else None,
    )


def parse_fee_bands(data: object) -> tuple[FeeBand, ...]:
    if not isinstance(data, (list, tuple)):
        raise ValueError("Faixas comerciais inválidas.")

    bands: list[FeeBand] = []

    for item in data:
        if not isinstance(item, Mapping):
            raise ValueError("Faixa comercial inválida.")

        bands.append(parse_fee_band(item))

    return tuple(bands)


def parse_fee_profile(
    data: Mapping[str, object],
) -> FeeProfile:
    cap = data.get("mandatory_percent_cap")

    return FeeProfile(
        bands=parse_fee_bands(data["bands"]),
        mandatory_percent=decimal(
            data["mandatory_percent"]
        ),
        mandatory_fixed_fee=decimal(
            data["mandatory_fixed_fee"]
        ),
        mandatory_percent_cap=(
            decimal(cap) if cap is not None else None
        ),
    )


def select_fee_band(
    bands: Sequence[FeeBand],
    price: Decimal,
) -> FeeBand:
    for band in bands:
        if price < band.minimum_price:
            continue

        maximum = band.maximum_price

        if maximum is None or price < maximum:
            return band

    raise ValueError(
        "Nenhuma faixa de taxa cobre o preço efetivo."
    )
