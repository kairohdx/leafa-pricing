from dataclasses import replace
from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import FeeBand
from app.modules.pricing.validation import (
    select_fee_band,
    validate_fee_bands,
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


def test_validate_fee_bands_sorts_input() -> None:
    result = validate_fee_bands(
        tuple(reversed(BANDS)),
        D("0"),
    )

    assert result == BANDS


def test_select_fee_band_boundary() -> None:
    assert select_fee_band(BANDS, D("49.99")) == BANDS[0]
    assert select_fee_band(BANDS, D("50")) == BANDS[1]


def test_validate_fee_bands_rejects_gap() -> None:
    bands = (
        BANDS[0],
        replace(BANDS[1], minimum_price=D("51")),
    )

    with pytest.raises(ValueError, match="contíguas"):
        validate_fee_bands(bands, D("0"))


def test_validate_fee_bands_rejects_excessive_rates() -> None:
    with pytest.raises(ValueError, match="menores que 100"):
        validate_fee_bands(BANDS, D("95"))


def test_validate_fee_bands_rejects_empty_profile() -> None:
    with pytest.raises(ValueError, match="sem faixas"):
        validate_fee_bands((), D("0"))