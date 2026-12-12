from dataclasses import replace
from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
    FeeProfile,
)
from app.modules.pricing.validation import (
    select_fee_band,
)


BANDS = (
    FeeBand(
        minimum_price=D("0"),
        maximum_price=D("50"),
        commission_percent=D("10"),
        fixed_fee=D("4"),
    ),
    FeeBand(
        minimum_price=D("50"),
        maximum_price=None,
        commission_percent=D("6"),
        fixed_fee=D("6"),
    ),
)


def test_fee_profile_sorts_input() -> None:
    result = FeeProfile(tuple(reversed(BANDS)))

    assert result.bands == BANDS


def test_select_fee_band_boundary() -> None:
    assert select_fee_band(BANDS, D("49.99")) == BANDS[0]
    assert select_fee_band(BANDS, D("50")) == BANDS[1]


def test_fee_profile_rejects_gap() -> None:
    bands = (
        BANDS[0],
        replace(BANDS[1], minimum_price=D("51")),
    )

    with pytest.raises(ValueError, match="contíguas"):
        FeeProfile(bands)


def test_fee_profile_rejects_excessive_rates() -> None:
    with pytest.raises(ValueError, match="menores que 100"):
        FeeProfile(BANDS, mandatory_percent=D("95"))


def test_fee_profile_rejects_empty_bands() -> None:
    with pytest.raises(ValueError, match="sem faixas"):
        FeeProfile(())


@pytest.mark.parametrize(
    "value",
    ["0", 0, 0.0, True, None],
)
def test_fee_band_requires_decimal_attributes(value: object) -> None:
    with pytest.raises(ValueError):
        FeeBand(value, None, D("0"), D("0"))


@pytest.mark.parametrize(
    "value",
    [
        D("-0.01"),
        D("NaN"),
        D("Infinity"),
        D("92233720368547758.08"),
        D("0.0000000000001"),
    ],
)
def test_fee_band_rejects_invalid_numeric_values(value: D) -> None:
    with pytest.raises(ValueError):
        FeeBand(value, None, D("0"), D("0"))


@pytest.mark.parametrize(
    "commission, fixed_fee",
    [
        (D("-0.01"), D("0")),
        (D("NaN"), D("0")),
        (D("0"), D("Infinity")),
        (D("0"), D("-0.01")),
    ],
)
def test_fee_band_validates_all_numeric_fields(
    commission: D,
    fixed_fee: D,
) -> None:
    with pytest.raises(ValueError):
        FeeBand(D("0"), None, commission, fixed_fee)


def test_fee_band_rejects_maximum_not_above_minimum() -> None:
    with pytest.raises(ValueError, match="maior que o mínimo"):
        FeeBand(D("10"), D("10"), D("0"), D("0"))


@pytest.mark.parametrize(
    "field, value",
    [
        ("percent", "10"),
        ("percent", D("-1")),
        ("percent", D("NaN")),
        ("fixed_amount", D("-1")),
        ("fixed_amount", D("Infinity")),
        ("percent_cap", D("-1")),
        ("percent_cap", D("0.0000000000001")),
    ],
)
def test_conditional_expense_validates_attributes(
    field: str,
    value: object,
) -> None:
    values: dict[str, object] = {
        "percent": D("0"),
        "fixed_amount": D("0"),
        "percent_cap": None,
    }
    values[field] = value

    with pytest.raises(ValueError):
        ConditionalExpense("Frete", **values)


def test_conditional_expense_requires_text_name() -> None:
    with pytest.raises(ValueError):
        ConditionalExpense(1, D("0"), D("0"))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"mandatory_percent": "0"},
        {"mandatory_fixed_fee": D("-1")},
        {"mandatory_fixed_fee": D("Infinity")},
        {"mandatory_percent_cap": D("-1")},
        {"mandatory_percent_cap": D("NaN")},
    ],
)
def test_fee_profile_requires_valid_decimal_attributes(
    kwargs: dict[str, object],
) -> None:
    with pytest.raises(ValueError):
        FeeProfile(BANDS, **kwargs)


def test_fee_profile_requires_tuple_of_fee_bands() -> None:
    with pytest.raises(ValueError):
        FeeProfile(list(BANDS))
    with pytest.raises(ValueError):
        FeeProfile(({"minimum_price": D("0")},))


def test_fee_profile_rejects_nonzero_first_band() -> None:
    with pytest.raises(ValueError, match="começar em zero"):
        FeeProfile((FeeBand(D("1"), None, D("0"), D("0")),))


def test_fee_profile_rejects_overlapping_bands() -> None:
    bands = (
        BANDS[0],
        replace(BANDS[1], minimum_price=D("49")),
    )

    with pytest.raises(ValueError, match="contíguas"):
        FeeProfile(bands)


def test_fee_profile_requires_open_ended_final_band() -> None:
    with pytest.raises(ValueError, match="última faixa"):
        FeeProfile((FeeBand(D("0"), D("50"), D("0"), D("0")),))