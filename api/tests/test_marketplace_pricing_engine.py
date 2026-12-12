from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
    FeeProfile,
    MaximumDiscountAvailable,
    MinimumPriceAvailable,
)
from app.modules.pricing.engine import PricingEngine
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
