from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
    FeeProfile,
    AvailablePricingResult,
    UnavailablePricingResult,
    MaximumDiscountAvailable,
    MinimumPriceAvailable,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.validation import parse_strategy_parameters
from app.modules.pricing.solver import effective_price


PROFILE = FeeProfile((
    FeeBand(D("0.00"), D("50.00"), D("10"), D("4.00")),
    FeeBand(D("50.00"), None, D("6"), D("6.00")),
))
BANDS = PROFILE.bands


def test_effective_price_and_fee_band_boundaries():
    assert effective_price("100.00", "25") == D("75.00")
    low = PricingEngine.simulate(D("13"), D("49.99"), D("0"), PROFILE)
    high = PricingEngine.simulate(D("13"), D("50.00"), D("0"), PROFILE)
    assert low.settlement.fee_band.maximum_price == D("50.00")
    assert low.settlement.commission == D("5.00")
    assert low.settlement.fixed_fee == D("4.00")
    assert high.settlement.fee_band.minimum_price == D("50.00")
    assert high.settlement.commission == D("3.00")
    assert high.settlement.fixed_fee == D("6.00")


def test_required_fees_and_conditional_expenses_are_separate():
    profile = FeeProfile(
        BANDS,
        mandatory_percent=D("6"),
        mandatory_fixed_fee=D("1"),
        mandatory_percent_cap=D("50"),
    )
    result = PricingEngine.simulate(D("20"), D("100"), D("0"), profile,
        conditional_expenses=[
            ConditionalExpense("Afiliado", D("10"), D("0")),
            ConditionalExpense("Frete", D("0"), D("3")),
        ])
    assert result.settlement.commission == D("6.00")
    assert result.settlement.mandatory_percent_fee == D("6.00")
    assert result.settlement.mandatory_fixed_fee == D("1.00")
    assert result.settlement.estimated_gain == D("61.00")
    assert result.settlement.conditional_expenses_total == D("13.00")
    assert result.settlement.gain_after_all_conditional_expenses == D("48.00")


def test_inverse_price_meets_fixed_gain_after_discount_and_rounding():
    result = PricingEngine.minimum_announced_price(D("13"), D("25"), "fixed", D("4"), PROFILE)
    assert isinstance(result, MinimumPriceAvailable)
    assert result.announced_price == D("31.10")
    assert result.promotion.settlement.effective_price == D("23.33")
    assert result.promotion.settlement.estimated_gain == D("4.00")
    previous_cent = PricingEngine.simulate(D("13"), D("31.09"), D("25"), PROFILE)
    assert previous_cent.settlement.estimated_gain < D("4.00")


def test_inverse_price_markup_is_over_cost_and_limits_include_tier_changes():
    result = PricingEngine.minimum_announced_price(D("20"), D("10"), "markup_percent", D("25"), PROFILE)
    assert isinstance(result, MinimumPriceAvailable)
    assert result.target_gain == D("5.00")
    assert result.promotion.settlement.estimated_gain >= D("5.00")
    limit = PricingEngine.maximum_discount(D("50"), D("13"), "fixed", D("0"), PROFILE)
    assert isinstance(limit, MaximumDiscountAvailable)
    assert limit.maximum_discount_percent > D("60")
    assert limit.simulation.settlement.estimated_gain >= 0


def test_solver_checks_every_band_when_profit_is_not_monotonic_across_threshold():
    discontinuous = FeeProfile((
        FeeBand(D("0"), D("50"), D("0"), D("0")),
        FeeBand(D("50"), None, D("0"), D("30")),
    ))
    below = PricingEngine.simulate(D("0"), D("49.99"), D("0"), discontinuous)
    at = PricingEngine.simulate(D("0"), D("50"), D("0"), discontinuous)
    assert below.settlement.estimated_gain > at.settlement.estimated_gain
    result = PricingEngine.minimum_announced_price(D("0"), D("0"), "fixed", D("45"), discontinuous)
    assert isinstance(result, MinimumPriceAvailable)
    assert result.announced_price == D("45.00")
    limit = PricingEngine.maximum_discount(D("100"), D("0"), "fixed", D("45"), discontinuous)
    assert isinstance(limit, MaximumDiscountAvailable)
    assert limit.simulation.settlement.estimated_gain >= D("45")


def test_fixed_gain_strategy_matches_requested_example_and_is_minimal():
    profile = FeeProfile((FeeBand(D("0"), None, D("10"), D("4")),))
    parameters = parse_strategy_parameters("fixed_gain", {"gain": "2.50"})
    result = PricingEngine.calculate(D("12"), parameters, profile=profile)

    assert isinstance(result, AvailablePricingResult)
    assert result.suggested_price == D("20.56")
    assert result.details.target_gain == D("2.50")
    assert result.details.estimated_gain == D("2.50")
    assert PricingEngine.simulate(D("12"), D("20.55"), D("0"), profile).settlement.estimated_gain < D("2.50")


def test_fixed_gain_allows_zero_and_uses_percentage_cap_and_fixed_fees():
    profile = FeeProfile(
        (FeeBand(D("0"), None, D("8"), D("2")),),
        mandatory_percent=D("5"),
        mandatory_fixed_fee=D("3"),
        mandatory_percent_cap=D("1"),
    )
    parameters = parse_strategy_parameters("fixed_gain", {"gain": "0"})
    result = PricingEngine.calculate(D("12"), parameters, profile=profile)

    assert isinstance(result, AvailablePricingResult)
    assert result.details.estimated_gain >= 0
    settlement = PricingEngine.simulate(D("12"), result.suggested_price, D("0"), profile).settlement
    assert settlement.mandatory_percent_fee <= D("1")
    assert settlement.mandatory_fixed_fee == D("3")
    assert settlement.estimated_gain >= 0
    previous = PricingEngine.simulate(D("12"), result.suggested_price - D("0.01"), D("0"), profile)
    assert previous.settlement.estimated_gain < 0


def test_fixed_gain_crosses_fee_band_and_respects_commercial_rounding():
    profile = FeeProfile((
        FeeBand(D("0"), D("50"), D("10"), D("4")),
        FeeBand(D("50"), None, D("6"), D("6")),
    ))
    parameters = parse_strategy_parameters("fixed_gain", {"gain": "45", "rounding": "ending_90"})
    result = PricingEngine.calculate(D("0"), parameters, profile=profile)

    assert isinstance(result, AvailablePricingResult)
    assert result.suggested_price >= D("50")
    assert result.suggested_price % D("1") == D("0.90")
    settled = PricingEngine.simulate(D("0"), result.suggested_price, D("0"), profile)
    assert settled.settlement.estimated_gain >= D("45")
    previous_allowed = PricingEngine.simulate(D("0"), result.suggested_price - D("1"), D("0"), profile)
    assert previous_allowed.settlement.estimated_gain < D("45")


def test_fixed_gain_unavailable_without_profile_or_when_target_exceeds_money_limit():
    parameters = parse_strategy_parameters("fixed_gain", {"gain": "2.50"})
    assert isinstance(PricingEngine.calculate(D("12"), parameters), UnavailablePricingResult)
    huge = parse_strategy_parameters("fixed_gain", {"gain": "92233720368547758.07"})
    assert isinstance(PricingEngine.calculate(D("1"), huge, profile=PROFILE), UnavailablePricingResult)


@pytest.mark.parametrize("rounding,expected,previous_step", [
    ("none", "12.10", "0.01"),
    ("integer", "13.00", "1.00"),
    ("ending_90", "12.90", "1.00"),
    ("ending_99", "12.99", "1.00"),
])
def test_fixed_gain_rounding_keeps_minimal_price_meeting_target(rounding, expected, previous_step):
    profile = FeeProfile((FeeBand(D("0"), None, D("0"), D("0")),))
    parameters = parse_strategy_parameters("fixed_gain", {"gain": "2.10", "rounding": rounding})
    result = PricingEngine.calculate(D("10"), parameters, profile=profile)

    assert isinstance(result, AvailablePricingResult)
    assert result.suggested_price == D(expected)
    prior = PricingEngine.simulate(D("10"), result.suggested_price - D(previous_step), D("0"), profile)
    assert prior.settlement.estimated_gain < D("2.10")


def test_fixed_gain_reference_reprices_when_costs_or_profile_rates_change():
    no_fees = FeeProfile((FeeBand(D("0"), None, D("0"), D("0")),))
    parameters = parse_strategy_parameters("fixed_gain", {"gain": "2"})
    first = PricingEngine.calculate(D("10"), parameters, profile=no_fees)
    changed_cost = PricingEngine.calculate(D("11"), parameters, profile=no_fees)
    changed_fees = PricingEngine.calculate(
        D("10"), parameters,
        profile=FeeProfile((FeeBand(D("0"), None, D("10"), D("1")),)),
    )

    assert isinstance(first, AvailablePricingResult)
    assert isinstance(changed_cost, AvailablePricingResult)
    assert isinstance(changed_fees, AvailablePricingResult)
    assert (first.suggested_price, changed_cost.suggested_price, changed_fees.suggested_price) == (
        D("12.00"), D("13.00"), D("14.44"),
    )


@pytest.mark.parametrize("discount", ["-1", "100.000001", "NaN"])
def test_effective_price_rejects_invalid_discounts(discount):
    with pytest.raises(ValueError):
        effective_price("10.00", discount)


def test_engine_rejects_gaps_and_percentages_that_cannot_be_inverted():
    gap = (
        BANDS[0],
        FeeBand(D("51.00"), None, D("6"), D("6.00")),
    )
    with pytest.raises(ValueError, match="contíguas"):
        FeeProfile(gap)
    with pytest.raises(ValueError, match="menores que 100"):
        FeeProfile(BANDS, mandatory_percent=D("95"))
