from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import ConditionalExpense
from app.modules.pricing.engine import PricingEngine


BANDS = [
    {"minimum_price": D("0.00"), "maximum_price": D("50.00"), "commission_percent": D("10"), "fixed_fee": D("4.00")},
    {"minimum_price": D("50.00"), "maximum_price": None, "commission_percent": D("6"), "fixed_fee": D("6.00")},
]


def test_effective_price_and_fee_band_boundaries():
    assert PricingEngine.effective_price("100.00", "25") == D("75.00")
    low = PricingEngine.simulate(D("13"), D("49.99"), D("0"), BANDS)
    high = PricingEngine.simulate(D("13"), D("50.00"), D("0"), BANDS)
    assert low["fee_band"]["maximum_price"] == "50.00"
    assert low["commission"] == "5.00" and low["fixed_fee"] == "4.00"
    assert high["fee_band"]["minimum_price"] == "50.00"
    assert high["commission"] == "3.00" and high["fixed_fee"] == "6.00"


def test_required_fees_and_conditional_expenses_are_separate():
    result = PricingEngine.simulate(D("20"), D("100"), D("0"), BANDS,
        mandatory_percent=D("6"), mandatory_fixed_fee=D("1"), mandatory_percent_cap=D("50"),
        conditional_expenses=[{"name": "Afiliado", "percent": "10", "fixed_amount": "0"},
                              {"name": "Frete", "percent": "0", "fixed_amount": "3"}])
    assert result["commission"] == "6.00"
    assert result["mandatory_percent_fee"] == "6.00"
    assert result["mandatory_fixed_fee"] == "1.00"
    assert result["estimated_gain"] == "61.00"
    assert result["conditional_expenses_total"] == "13.00"
    assert result["gain_after_all_conditional_expenses"] == "48.00"


def test_settlement_accepts_typed_conditional_expenses():
    legacy_expenses = [
        {"name": "Afiliado", "percent": "10", "fixed_amount": "0"},
        {"name": "Frete", "percent": "0", "fixed_amount": "3"},
    ]
    typed_expenses = [
        ConditionalExpense("Afiliado", D("10"), D("0")),
        ConditionalExpense("Frete", D("0"), D("3")),
    ]

    legacy = PricingEngine.settlement(
        D("20"), D("100"), BANDS, conditional_expenses=legacy_expenses
    )
    typed = PricingEngine.settlement(
        D("20"), D("100"), BANDS, conditional_expenses=typed_expenses
    )

    assert typed == legacy


def test_inverse_price_meets_fixed_gain_after_discount_and_rounding():
    result = PricingEngine.minimum_announced_price(D("13"), D("25"), "fixed", D("4"), BANDS)
    assert result["status"] == "available"
    assert result["announced_price"] == "31.10"
    assert result["promotion"]["effective_price"] == "23.33"
    assert result["promotion"]["estimated_gain"] == "4.00"
    previous_cent = PricingEngine.simulate(D("13"), D("31.09"), D("25"), BANDS)
    assert D(previous_cent["estimated_gain"]) < D("4.00")


def test_inverse_price_markup_is_over_cost_and_limits_include_tier_changes():
    result = PricingEngine.minimum_announced_price(D("20"), D("10"), "markup_percent", D("25"), BANDS)
    assert D(result["target_gain"]) == D("5.00")
    assert D(result["promotion"]["estimated_gain"]) >= D("5.00")
    limit = PricingEngine.maximum_discount(D("50"), D("13"), "fixed", D("0"), BANDS)
    assert limit["status"] == "available"
    assert D(limit["maximum_discount_percent"]) > D("60")
    assert D(limit["simulation"]["estimated_gain"]) >= 0


def test_solver_checks_every_band_when_profit_is_not_monotonic_across_threshold():
    discontinuous = [
        {"minimum_price": D("0"), "maximum_price": D("50"), "commission_percent": D("0"), "fixed_fee": D("0")},
        {"minimum_price": D("50"), "maximum_price": None, "commission_percent": D("0"), "fixed_fee": D("30")},
    ]
    below = PricingEngine.simulate(D("0"), D("49.99"), D("0"), discontinuous)
    at = PricingEngine.simulate(D("0"), D("50"), D("0"), discontinuous)
    assert D(below["estimated_gain"]) > D(at["estimated_gain"])
    result = PricingEngine.minimum_announced_price(D("0"), D("0"), "fixed", D("45"), discontinuous)
    assert result["announced_price"] == "45.00"
    limit = PricingEngine.maximum_discount(D("100"), D("0"), "fixed", D("45"), discontinuous)
    assert D(limit["simulation"]["estimated_gain"]) >= D("45")


@pytest.mark.parametrize("discount", ["-1", "100.000001", "NaN"])
def test_effective_price_rejects_invalid_discounts(discount):
    with pytest.raises(ValueError):
        PricingEngine.effective_price("10.00", discount)


def test_engine_rejects_gaps_and_percentages_that_cannot_be_inverted():
    gap = [BANDS[0], {**BANDS[1], "minimum_price": D("51.00")}]
    with pytest.raises(ValueError, match="contíguas"):
        PricingEngine.minimum_announced_price(D("10"), D("0"), "fixed", D("1"), gap)
    with pytest.raises(ValueError, match="menores que 100"):
        PricingEngine.minimum_announced_price(D("10"), D("0"), "fixed", D("1"), BANDS, D("95"))
