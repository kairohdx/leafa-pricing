from fractions import Fraction
from random import Random
import pytest
from decimal import Decimal


from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.solver import (
    _first_commercial_cents,
    _RATE_DENOMINATOR,
    _HALF_RATE,
    resolve_commercial_price,
)
from app.modules.pricing.domain import (
    AvailablePricingResult,
    CommercialPricingDetails,
    FeeBand,
    FeeProfile,
    SimplePricingDetails,
    UnavailablePricingResult,
)
from app.modules.pricing.validation import parse_strategy_parameters


def brute_force(
    low: int,
    high: int,
    rates: list[int],
    retained_ratio: Fraction,
    fixed_cost_cents: Fraction,
    step: int = 1,
    offset: int = 0,
) -> int | None:
    for price in range(low, high + 1):
        if price % step != offset:
            continue
        fees = sum(
            (price * rate + _HALF_RATE)
            // _RATE_DENOMINATOR
            for rate in rates
        )

        net = (
            price * retained_ratio
            - fees
            - fixed_cost_cents
        )

        if net >= 0:
            return price

    return None


def test_commercial_markup():
    result = _first_commercial_cents(
        low=0,
        high=4999,
        rates=[10**13],
        retained_ratio=Fraction(10, 13),
        fixed_cost_cents=Fraction(2021),
    )

    assert result == 3020


def test_commercial_without_fees():
    result = _first_commercial_cents(
        low=0,
        high=10000,
        rates=[],
        retained_ratio=Fraction(10, 13),
        fixed_cost_cents=Fraction(1000),
    )

    assert result == 1300


def test_commercial_impossible_target():
    result = _first_commercial_cents(
        low=0,
        high=10000,
        rates=[8 * 10**13],
        retained_ratio=Fraction(1, 2),
        fixed_cost_cents=Fraction(1000),
    )

    assert result is None


def test_commercial_exact_boundary():
    result = _first_commercial_cents(
        low=1300,
        high=1300,
        rates=[],
        retained_ratio=Fraction(10, 13),
        fixed_cost_cents=Fraction(1000),
    )

    assert result == 1300


def test_commercial_against_brute_force():
    rng = Random(42)

    for _ in range(1000):
        low = rng.randint(0, 100)
        high = low + rng.randint(0, 500)

        rates = [
            rng.randint(0, 30) * 10**12
            for _ in range(rng.randint(0, 3))
        ]

        retained = Fraction(
            rng.randint(1, 100),
            100,
        )

        fixed = Fraction(
            rng.randint(0, 2000),
            rng.choice([1, 2, 3, 10]),
        )

        args = (low, high, rates, retained, fixed)

        for step, offset in [
            (1, 0),
            (100, 0),
            (100, 90),
            (100, 99),
        ]:
            expected = brute_force(
                *args,
                step=step,
                offset=offset,
            )

            actual = _first_commercial_cents(
                *args,
                step=step,
                offset=offset,
            )

            assert actual == expected, (
                f"Parameters: {args}; "
                f"step={step}; offset={offset}; "
                f"expected={expected}; actual={actual}"
            )


@pytest.mark.parametrize(
    "step, offset, expected",
    [
        (1, 0, 3020),
        (100, 0, 3100),
        (100, 90, 3090),
        (100, 99, 3099),
    ],
)
def test_commercial_rounding(step, offset, expected):
    result = _first_commercial_cents(
        low=0,
        high=10000,
        rates=[10**13],
        retained_ratio=Fraction(10, 13),
        fixed_cost_cents=Fraction(2021),
        step=step,
        offset=offset,
    )

    assert result == expected


def test_commercial_empty_price_grid():
    result = _first_commercial_cents(
        low=3000,
        high=3089,
        rates=[],
        retained_ratio=Fraction(1),
        fixed_cost_cents=Fraction(0),
        step=100,
        offset=90,
    )

    assert result is None


@pytest.fixture
def commercial_bands():
    return [
        FeeBand(
            minimum_price=Decimal("0"),
            maximum_price=Decimal("50"),
            commission_percent=Decimal("10"),
            fixed_fee=Decimal("4"),
        ),
        FeeBand(
            minimum_price=Decimal("50"),
            maximum_price=None,
            commission_percent=Decimal("6"),
            fixed_fee=Decimal("6"),
        ),
    ]


@pytest.mark.parametrize(
    "strategy, expected",
    [
        ("markup_fees", Decimal("30.90")),
        ("margin_fees", Decimal("33.90")),
    ],
)
def test_resolve_commercial_price(
    commercial_bands,
    strategy,
    expected,
):
    result = resolve_commercial_price(
        cost=Decimal("16.21"),
        strategy=strategy,
        percentage=Decimal("30"),
        profile=FeeProfile(tuple(commercial_bands)),
        rounding="ending_90",
    )

    assert result == expected


def test_resolve_crossing_fee_band(commercial_bands):
    result = resolve_commercial_price(
        cost=Decimal("40.97"),
        strategy="markup_fees",
        percentage=Decimal("0"),
        profile=FeeProfile(tuple(commercial_bands)),
        rounding="integer",
    )

    assert result == Decimal("50")


def test_resolve_expensive_next_band(commercial_bands):
    commercial_bands[1] = FeeBand(
        minimum_price=Decimal("50"),
        maximum_price=None,
        commission_percent=Decimal("10"),
        fixed_fee=Decimal("8"),
    )

    result = resolve_commercial_price(
        cost=Decimal("40.97"),
        strategy="markup_fees",
        percentage=Decimal("0"),
        profile=FeeProfile(tuple(commercial_bands)),
        rounding="integer",
    )

    assert result == Decimal("55")


@pytest.mark.parametrize(
    "cap, expected",
    [
        (None, Decimal("1250")),
        (Decimal("50"), Decimal("1050")),
    ],
)
def test_resolve_capped_fee(cap, expected):
    profile = FeeProfile(
        (
        FeeBand(
            minimum_price=Decimal("0"),
            maximum_price=None,
            commission_percent=Decimal("0"),
            fixed_fee=Decimal("0"),
        ),
        ),
        mandatory_percent=Decimal("20"),
        mandatory_percent_cap=cap,
    )

    result = resolve_commercial_price(
        cost=Decimal("1000"),
        strategy="markup_fees",
        percentage=Decimal("0"),
        profile=profile,
        rounding="integer",
    )

    assert result == expected


@pytest.mark.parametrize(
    "strategy, parameters, expected_price, expected_gain",
    [
        (
            "markup_fees",
            {"percentage": "30", "rounding": "ending_90"},
            "30.90",
            "7.60",
        ),
        (
            "margin_fees",
            {
                "margin": "30",
                "fee_source": "profile",
                "rounding": "ending_90",
            },
            "33.90",
            "10.30",
        ),
    ],
)
def test_calculate_with_profile(
    commercial_bands,
    strategy,
    parameters,
    expected_price,
    expected_gain,
):
    result = PricingEngine.calculate(
        Decimal("16.21"),
        parse_strategy_parameters(strategy, parameters),
        profile=FeeProfile(tuple(commercial_bands)),
    )

    assert isinstance(result, AvailablePricingResult)
    assert result.suggested_price == Decimal(expected_price)
    assert isinstance(result.details, CommercialPricingDetails)
    details = result.details
    assert details.estimated_gain == Decimal(expected_gain)

    if strategy == "markup_fees":
        assert details.resulting_markup_percent is not None
        assert details.resulting_markup_percent >= 30
    else:
        assert details.resulting_margin_percent is not None
        assert details.resulting_margin_percent >= 30


def test_calculate_manual_margin_fees(commercial_bands):
    parameters = {
        "margin": "30",
        "fees": "10",
        "fixed_cost": "4",
        "rounding": "ending_90",
    }

    original = PricingEngine.calculate(
        Decimal("16.21"),
        parse_strategy_parameters("margin_fees", parameters),
    )

    explicit_manual = PricingEngine.calculate(
        Decimal("16.21"),
        parse_strategy_parameters(
            "margin_fees",
            parameters | {"fee_source": "manual"},
        ),
    )

    with_profile = PricingEngine.calculate(
        Decimal("16.21"),
        parse_strategy_parameters("margin_fees", parameters),
        profile=FeeProfile(tuple(commercial_bands)),
    )

    assert isinstance(original, AvailablePricingResult)
    assert original.suggested_price == Decimal("33.90")
    assert isinstance(original.details, SimplePricingDetails)

    assert isinstance(explicit_manual, AvailablePricingResult)
    assert explicit_manual.suggested_price == Decimal("33.90")
    assert original.details == explicit_manual.details

    assert original == with_profile


@pytest.mark.parametrize(
    "strategy, parameters",
    [
        (
            "markup_fees",
            {"percentage": "30"},
        ),
        (
            "margin_fees",
            {"margin": "30", "fee_source": "profile"},
        ),
    ],
)
def test_calculate_missing_profile(strategy, parameters):
    result = PricingEngine.calculate(
        Decimal("16.21"),
        parse_strategy_parameters(strategy, parameters),
    )

    assert isinstance(result, UnavailablePricingResult)
    assert result.reason == "Perfil comercial indisponível."


def test_calculate_unreachable_target(commercial_bands):
    result = PricingEngine.calculate(
        Decimal("16.21"),
        parse_strategy_parameters(
            "margin_fees",
            {
                "margin": "99",
                "fee_source": "profile",
            },
        ),
        profile=FeeProfile(tuple(commercial_bands)),
    )

    assert isinstance(result, UnavailablePricingResult)
