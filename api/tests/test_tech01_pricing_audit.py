"""Reproducible bounded diagnostics used by the TECH-01 audit report.

These tests compare the production integer solvers with exhaustive references
over small domains. They intentionally do not change pricing behavior.
"""
from decimal import Decimal
from fractions import Fraction

from app.modules.pricing.domain import FeeBand, FeeProfile, FixedGainParameters, MarkupFeesParameters
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import money_round
from app.modules.pricing.solver import _first_commercial_cents, _first_net_cents


def _half_up_fraction(value: Fraction) -> int:
    quotient, remainder = divmod(value.numerator, value.denominator)
    return quotient + (2 * remainder >= value.denominator)


def _net_cents(cents: int, rates: list[int]) -> int:
    # Rates use the solver's integer scale (percentage * 10**12).
    denominator = 10**14
    fees = sum(_half_up_fraction(Fraction(cents * rate, denominator)) for rate in rates)
    return cents - fees


def test_net_solver_matches_exhaustive_fee_rounding_on_bounded_intervals():
    cases = [
        (0, 500, [10_000_000_000_000]),
        (37, 900, [7_500_000_000_000, 2_500_000_000_000]),
        (100, 1_800, [33_333_333_333, 12_345_678_901]),
        (1_700, 2_500, [99_000_000_000_000]),
        (0, 2_000, [10_000_000_000_000, 10_000_000_000_000, 5_000_000_000_000]),
    ]
    for low, high, rates in cases:
        for target in range(-4, high + 2, 7):
            expected = next((c for c in range(low, high + 1) if _net_cents(c, rates) >= target), None)
            assert _first_net_cents(low, high, rates, target) == expected


def test_commercial_solver_matches_exhaustive_fraction_reference():
    cases = [
        (0, 700, [10_000_000_000_000], Fraction(1), Fraction(0), 1, 0),
        (100, 900, [5_000_000_000_000, 2_500_000_000_000], Fraction(9, 10), Fraction(125, 100), 1, 0),
        (0, 2_000, [12_345_678_901], Fraction(3, 4), Fraction(0), 100, 90),
        (0, 2_000, [20_000_000_000_000], Fraction(1), Fraction(250, 100), 100, 99),
    ]
    for low, high, rates, retained, fixed, step, offset in cases:
        expected = None
        for cents in range(low, high + 1):
            if (cents - offset) % step:
                continue
            gross = _half_up_fraction(retained * cents - fixed)
            fees = sum(_half_up_fraction(Fraction(cents * rate, 10**14)) for rate in rates)
            if gross - fees >= 0:
                expected = cents
                break
        assert _first_commercial_cents(
            low, high, rates, retained, fixed, step=step, offset=offset
        ) == expected


def test_fixed_gain_zero_exposes_cent_rounded_target_semantics():
    cost = Decimal("16.712805309734513")
    profile = FeeProfile((FeeBand(Decimal(0), None, Decimal(10), Decimal(4)),))

    fixed_gain = PricingEngine.calculate(cost, FixedGainParameters(Decimal(0)), profile=profile)
    markup_fees = PricingEngine.calculate(cost, MarkupFeesParameters(Decimal(0)), profile=profile)

    assert fixed_gain.suggested_price == Decimal("23.01")
    assert fixed_gain.details.estimated_gain == Decimal("0.00")
    assert fixed_gain.suggested_price - cost - fixed_gain.details.fees_amount < 0
    assert markup_fees.suggested_price == Decimal("23.02")


def test_direct_profile_price_is_minimal_on_small_cent_domain():
    cases = [
        (Decimal("1.23"), FeeProfile((FeeBand(Decimal(0), None, Decimal(10), Decimal(0)),))),
        (Decimal("7.11"), FeeProfile((
            FeeBand(Decimal(0), Decimal(10), Decimal(5), Decimal("0.20")),
            FeeBand(Decimal(10), None, Decimal(15), Decimal("0.35")),
        ))),
        (Decimal("2.01"), FeeProfile((FeeBand(Decimal(0), None, Decimal(8), Decimal("0.15")),),
                                     mandatory_percent=Decimal(4), mandatory_fixed_fee=Decimal("0.10"),
                                     mandatory_percent_cap=Decimal("0.60"))),
    ]
    for cost, profile in cases:
        result = PricingEngine.calculate(cost, MarkupFeesParameters(Decimal(10)), profile=profile)
        assert result.suggested_price - result.details.total_cost >= result.details.target_gain
        previous = result.suggested_price - Decimal("0.01")
        if previous >= 0:
            settlement = PricingEngine.settlement(cost, previous, profile)
            # The selected result is minimal under the engine's fee and gain conventions.
            assert settlement.estimated_gain < result.details.target_gain


def test_money_rounding_rule_used_by_zero_gain_diagnostic():
    # Confirms the diagnostic's premise: final settlement gains are exposed in cents.
    assert money_round(Decimal("-0.002805309734513")) == Decimal("0.00")
