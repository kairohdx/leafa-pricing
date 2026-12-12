from dataclasses import FrozenInstanceError
from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import (
    AvailablePricingResult,
    ConditionalExpense,
    FeeBand,
    FeeProfile,
    MaximumDiscountAvailable,
    MaximumDiscountUnavailable,
    MinimumPriceAvailable,
    MinimumPriceUnavailable,
    UnavailablePricingResult,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import MAX_MONEY
from app.modules.pricing.serialization import (
    serialize_maximum_discount_result,
    serialize_minimum_announced_price_result,
    serialize_pricing_result,
    serialize_settlement_result,
    serialize_simulation_result,
)
from app.modules.pricing.validation import parse_strategy_parameters


PROFILE = FeeProfile((FeeBand(D("0"), None, D("10"), D("1")),))


def test_calculate_results_are_typed_immutable_and_serialized_at_the_boundary():
    parameters = parse_strategy_parameters(
        "markup_percent",
        {"percentage": "30"},
    )
    available = PricingEngine.calculate(D("100"), parameters)

    assert isinstance(available, AvailablePricingResult)
    assert available.suggested_price == D("130.00")
    with pytest.raises(FrozenInstanceError):
        setattr(available, "suggested_price", D("1"))

    serialized = serialize_pricing_result(available)
    assert serialized["status"] == "available"
    assert serialized["strategy_key"] == "markup_percent"
    assert serialized["suggested_price"] == str(available.suggested_price)
    assert serialized["details"] == {
        "rounding": "none",
        "fees_amount": "0",
        "resulting_margin_percent": str(
            available.details.resulting_margin_percent
        ),
    }

    unavailable = PricingEngine.calculate(None, parameters)
    assert isinstance(unavailable, UnavailablePricingResult)
    assert unavailable.base_cost is None
    with pytest.raises(FrozenInstanceError):
        setattr(unavailable, "reason", "changed")
    unavailable_json = serialize_pricing_result(unavailable)
    assert unavailable_json["status"] == "unavailable"
    assert unavailable_json["suggested_price"] is None
    assert unavailable_json["reason"] == "Custo-base indisponível."


def test_settlement_keeps_negative_gains_and_typed_conditional_expenses():
    settlement = PricingEngine.settlement(
        D("20"),
        D("10"),
        PROFILE,
        (ConditionalExpense("Afiliação", D("10"), D("1"), D("1")),),
    )

    assert settlement.estimated_gain == D("-12.00")
    assert settlement.conditional_expenses[0].name == "Afiliação"
    assert settlement.conditional_expenses[0].amount == D("2.00")
    assert settlement.conditional_expenses[0].gain_after_expense == D("-14.00")
    serialized = serialize_settlement_result(settlement)
    assert serialized["estimated_gain"] == "-12.00"
    assert serialized["conditional_expenses"] == [
        {
            "name": "Afiliação",
            "amount": "2.00",
            "gain_after_expense": "-14.00",
        }
    ]


def test_simulation_and_inverse_results_have_explicit_serializers():
    simulation = PricingEngine.simulate(D("2"), D("10"), D("0"), PROFILE)
    simulation_json = serialize_simulation_result(simulation)
    assert simulation_json["announced_price"] == "10.00"
    assert simulation_json["estimated_gain"] == "6.00"

    minimum = PricingEngine.minimum_announced_price(
        D("2"),
        D("0"),
        "fixed",
        D("1"),
        PROFILE,
    )
    assert isinstance(minimum, MinimumPriceAvailable)
    minimum_json = serialize_minimum_announced_price_result(minimum)
    assert minimum_json["announced_price"] == str(minimum.announced_price)

    maximum = PricingEngine.maximum_discount(
        D("10"),
        D("2"),
        "fixed",
        D("0"),
        PROFILE,
    )
    assert isinstance(maximum, MaximumDiscountAvailable)
    maximum_json = serialize_maximum_discount_result(maximum)
    assert maximum_json["maximum_discount_percent"] == str(
        maximum.maximum_discount_percent
    )


def test_inverse_searches_return_typed_unavailable_results():
    impossible_target = MAX_MONEY
    minimum = PricingEngine.minimum_announced_price(
        D("0"),
        D("0"),
        "fixed",
        impossible_target,
        PROFILE,
    )
    maximum = PricingEngine.maximum_discount(
        D("10"),
        D("0"),
        "fixed",
        impossible_target,
        PROFILE,
    )

    assert isinstance(minimum, MinimumPriceUnavailable)
    assert isinstance(maximum, MaximumDiscountUnavailable)
    assert serialize_minimum_announced_price_result(minimum)["announced_price"] is None
    assert serialize_maximum_discount_result(maximum)["maximum_discount_percent"] is None
