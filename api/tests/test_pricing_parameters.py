from dataclasses import FrozenInstanceError
from decimal import Decimal as D

import pytest

from app.modules.pricing.domain import (
    AvailablePricingResult,
    CostMultiplierParameters,
    FixedAdditionParameters,
    FixedGainParameters,
    ManualMarginFeesParameters,
    MarkupFeesParameters,
    MarkupPercentParameters,
    ProfileMarginFeesParameters,
    TargetMarginParameters,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.serialization import serialize_strategy_parameters
from app.modules.pricing.validation import parse_strategy_parameters


@pytest.mark.parametrize(
    "strategy, raw, expected, serialized",
    [
        (
            "markup_percent",
            {"percentage": "12.5"},
            MarkupPercentParameters(D("12.5")),
            {"percentage": "12.5", "rounding": "none"},
        ),
        (
            "target_margin",
            {"margin": "20", "rounding": "ending_99"},
            TargetMarginParameters(D("20"), "ending_99"),
            {"margin": "20", "rounding": "ending_99"},
        ),
        (
            "margin_fees",
            {"margin": "20", "fees": "10", "fixed_cost": "4"},
            ManualMarginFeesParameters(D("20"), D("10"), D("4")),
            {
                "margin": "20",
                "fees": "10",
                "fixed_cost": "4",
                "fee_source": "manual",
                "rounding": "none",
            },
        ),
        (
            "margin_fees",
            {"margin": "20", "fee_source": "profile"},
            ProfileMarginFeesParameters(D("20")),
            {"margin": "20", "fee_source": "profile", "rounding": "none"},
        ),
        (
            "markup_fees",
            {"percentage": "30"},
            MarkupFeesParameters(D("30")),
            {"percentage": "30", "rounding": "none"},
        ),
        (
            "cost_multiplier",
            {"multiplier": "1.25"},
            CostMultiplierParameters(D("1.25")),
            {"multiplier": "1.25", "rounding": "none"},
        ),
        (
            "fixed_addition",
            {"addition": "4.50"},
            FixedAdditionParameters(D("4.50")),
            {"addition": "4.50", "rounding": "none"},
        ),
        (
            "fixed_gain",
            {"gain": "2.50", "rounding": "ending_90"},
            FixedGainParameters(D("2.50"), "ending_90"),
            {"gain": "2.50", "rounding": "ending_90"},
        ),
    ],
)
def test_strategy_parameter_conversion_and_serialization(
    strategy,
    raw,
    expected,
    serialized,
):
    parameters = parse_strategy_parameters(strategy, raw)

    assert parameters == expected
    assert serialize_strategy_parameters(parameters) == serialized


def test_strategy_parameters_are_immutable():
    parameters = MarkupPercentParameters(D("10"))

    with pytest.raises(FrozenInstanceError):
        setattr(parameters, "percentage", D("20"))


def test_margin_fee_source_is_derived_from_parameter_type():
    assert serialize_strategy_parameters(
        ManualMarginFeesParameters(D("20"), D("10"), D("0"))
    )["fee_source"] == "manual"
    assert serialize_strategy_parameters(
        ProfileMarginFeesParameters(D("20"))
    )["fee_source"] == "profile"


@pytest.mark.parametrize(
    "strategy, parameters",
    [
        ("unknown", {"percentage": "1"}),
        ("markup_percent", {}),
        ("markup_percent", {"percentage": True}),
        ("markup_percent", {"percentage": "-1"}),
        ("markup_percent", {"percentage": "NaN"}),
        ("target_margin", {"margin": "100"}),
        ("target_margin", {"margin": D("-1")}),
        ("target_margin", {"margin": "10", "rounding": "invalid"}),
        (
            "margin_fees",
            {"margin": "80", "fees": "20", "fixed_cost": "0"},
        ),
        (
            "margin_fees",
            {"margin": "20", "fee_source": "manual"},
        ),
        (
            "margin_fees",
            {"margin": "20", "fees": "-1", "fixed_cost": "0"},
        ),
        (
            "margin_fees",
            {"margin": "20", "fees": "10", "fixed_cost": "Infinity"},
        ),
        (
            "margin_fees",
            {
                "margin": "20",
                "fee_source": "profile",
                "fees": "10",
                "fixed_cost": "0",
            },
        ),
        ("margin_fees", {"margin": "20", "fees": "1", "fixed_cost": "0", "fee_source": "other"}),
        ("markup_fees", {"percentage": "10", "rounding": []}),
        ("cost_multiplier", {"multiplier": "0"}),
        ("cost_multiplier", {"multiplier": "-1"}),
        ("fixed_addition", {"addition": "-1"}),
        ("fixed_addition", {"addition": "Infinity"}),
        ("fixed_addition", {"addition": "1", "unexpected": "value"}),
        ("fixed_gain", {"gain": "-1"}),
        ("fixed_gain", {"gain": True}),
        ("fixed_gain", {"gain": 0.5}),
        ("fixed_gain", {"gain": "NaN"}),
        ("fixed_gain", {"gain": "1", "unexpected": "value"}),
    ],
)
def test_strategy_parameter_conversion_rejects_invalid_values(
    strategy,
    parameters,
):
    with pytest.raises(ValueError):
        parse_strategy_parameters(strategy, parameters)


def test_engine_derives_strategy_from_parameter_type():
    parameters = FixedAdditionParameters(D("5"))

    result = PricingEngine.calculate(D("10"), parameters)

    assert isinstance(result, AvailablePricingResult)
    assert result.suggested_price == D("15.00")


def test_parameter_dataclasses_reject_non_decimal_runtime_values():
    with pytest.raises(ValueError, match="deve ser Decimal"):
        MarkupPercentParameters("10")
