"""Reproducible bounded diagnostics used by the TECH-01 audit report.

These tests compare the production integer solvers with exhaustive references
over small domains and preserve TECH-01.1 pricing regressions.
"""
from decimal import Decimal
from fractions import Fraction

from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
    FeeProfile,
    FixedGainParameters,
    MarkupFeesParameters,
    MinimumPriceUnavailable,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import commercial_round, money_round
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


def test_fixed_gain_zero_rejects_subcent_loss():
    cost = Decimal("16.712805309734513")
    profile = FeeProfile((FeeBand(Decimal(0), None, Decimal(10), Decimal(4)),))

    fixed_gain = PricingEngine.calculate(cost, FixedGainParameters(Decimal(0)), profile=profile)
    markup_fees = PricingEngine.calculate(cost, MarkupFeesParameters(Decimal(0)), profile=profile)

    assert fixed_gain.suggested_price == Decimal("23.02")
    assert fixed_gain.details.estimated_gain == Decimal("0.01")
    assert fixed_gain.suggested_price - cost - fixed_gain.details.fees_amount > 0
    assert markup_fees.suggested_price == Decimal("23.02")
    rejected = PricingEngine.settlement(cost, Decimal("23.01"), profile)
    assert rejected.estimated_gain == Decimal("0.00")
    assert PricingEngine.exact_gain_after_expenses(cost, rejected) < 0


def test_direct_profile_price_is_minimal_over_entire_bounded_domain():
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
        cents = range(int(result.suggested_price * 100) + 1)
        valid_prices = []
        for price_cents in cents:
            price = Decimal(price_cents) / 100
            band = next(b for b in profile.bands
                        if b.minimum_price <= price and
                        (b.maximum_price is None or price < b.maximum_price))
            commission = _half_up_fraction(
                Fraction(price_cents) * Fraction(band.commission_percent) / 100
            )
            mandatory = _half_up_fraction(
                Fraction(price_cents) * Fraction(profile.mandatory_percent) / 100
            )
            if profile.mandatory_percent_cap is not None:
                mandatory = min(mandatory, int(profile.mandatory_percent_cap * 100))
            fees = commission + mandatory + int(band.fixed_fee * 100) + int(profile.mandatory_fixed_fee * 100)
            gain = Fraction(price_cents - fees, 100) - Fraction(cost)
            if gain >= Fraction(result.details.target_gain):
                valid_prices.append(price)
        assert valid_prices[0] == result.suggested_price
        assert len(valid_prices) > 0


def test_money_rounding_rule_used_by_zero_gain_diagnostic():
    # Confirms the diagnostic's premise: final settlement gains are exposed in cents.
    assert money_round(Decimal("-0.002805309734513")) == Decimal("0.00")


def test_fixed_gain_preserves_targets_with_more_than_two_decimal_places():
    cost = Decimal("1.234567")
    target = Decimal("0.004321")
    profile = FeeProfile((FeeBand(Decimal(0), None, Decimal(0), Decimal(0)),))
    result = PricingEngine.minimum_announced_price(
        cost, Decimal(0), "fixed", target, profile
    )
    assert result.announced_price == Decimal("1.24")
    assert result.target_gain == target


def test_commercial_rounding_preserves_all_already_eligible_cent_values():
    for cents in range(100):
        value = Decimal("32") + Decimal(cents) / 100
        ending_90 = commercial_round(value, "ending_90")
        ending_99 = commercial_round(value, "ending_99")
        expected_90 = value if cents >= 90 else Decimal("32.90")
        expected_99 = value if cents == 99 else Decimal("32.99")
        assert ending_90 == expected_90
        assert ending_99 == expected_99
        assert ending_90 >= value and ending_99 >= value


def _reference_fee_cents(price_cents: int, percentage: Decimal) -> int:
    return _half_up_fraction(Fraction(price_cents) * Fraction(percentage) / 100)


def _reference_exact_gain(cost, price_cents, profile, expenses=()):
    price = Fraction(price_cents, 100)
    price_value = Decimal(price_cents) / 100
    band = next(b for b in profile.bands
                if b.minimum_price <= price_value and
                (b.maximum_price is None or price_value < b.maximum_price))
    commission = Fraction(_reference_fee_cents(price_cents, band.commission_percent), 100)
    mandatory = Fraction(_reference_fee_cents(price_cents, profile.mandatory_percent), 100)
    if profile.mandatory_percent_cap is not None:
        mandatory = min(mandatory, Fraction(profile.mandatory_percent_cap))
    fees = commission + mandatory + Fraction(band.fixed_fee + profile.mandatory_fixed_fee)
    conditional = Fraction(0)
    for expense in expenses:
        amount = Fraction(_reference_fee_cents(price_cents, expense.percent), 100)
        if expense.percent_cap is not None:
            amount = min(amount, Fraction(expense.percent_cap))
        conditional += amount + Fraction(expense.fixed_amount)
    return price - fees - Fraction(cost) - conditional


def test_inverse_price_matches_independent_global_enumeration():
    profile = FeeProfile((
        FeeBand(Decimal(0), Decimal(8), Decimal("17.5"), Decimal("0.13")),
        FeeBand(Decimal(8), None, Decimal("4.25"), Decimal("0.41")),
    ), mandatory_percent=Decimal("12.125"), mandatory_fixed_fee=Decimal("0.07"),
       mandatory_percent_cap=Decimal("0.55"))
    expense = ConditionalExpense("conditional", Decimal("3.75"), Decimal("0.11"), Decimal("0.23"))
    cases = [(Decimal("1.235"), Decimal(0)), (Decimal("3.1275"), Decimal("0.005")),
             (Decimal("6.009"), Decimal("1.234")), (Decimal("9.99"), Decimal("0.25"))]
    for cost, target in cases:
        expected = next(
            (c for c in range(2_000)
             if _reference_exact_gain(cost, c, profile, (expense,)) >= Fraction(target)),
            None,
        )
        result = PricingEngine.minimum_announced_price(
            cost, Decimal(0), "fixed", target, profile,
            conditional_expenses=(expense,),
        )
        if expected is None:
            assert isinstance(result, MinimumPriceUnavailable)
        else:
            assert result.announced_price == Decimal(expected) / 100
            assert _reference_exact_gain(cost, expected, profile, (expense,)) >= Fraction(target)


def test_inverse_price_is_globally_minimal_for_every_rounding_policy():
    profile = FeeProfile((FeeBand(Decimal(0), None, Decimal("7.25"), Decimal("0.17")),),
                         mandatory_percent=Decimal("2.5"), mandatory_fixed_fee=Decimal("0.03"))
    policies = {
        "none": lambda cents: True,
        "integer": lambda cents: cents % 100 == 0,
        "ending_90": lambda cents: cents % 100 >= 90,
        "ending_99": lambda cents: cents % 100 == 99,
    }
    for policy, eligible in policies.items():
        cost, target = Decimal("2.047"), Decimal("0.083")
        result = PricingEngine.minimum_announced_price(
            cost, Decimal(0), "fixed", target, profile, rounding=policy
        )
        expected = next(
            (c for c in range(5_000)
             if eligible(c) and _reference_exact_gain(cost, c, profile) >= Fraction(target)),
            None,
        )
        assert not isinstance(result, MinimumPriceUnavailable)
        assert result.announced_price == Decimal(expected) / 100


def test_discounted_inverse_matches_brute_force_across_fee_band_transition():
    profile = FeeProfile((
        FeeBand(Decimal(0), Decimal(8), Decimal("17.5"), Decimal("0.13")),
        FeeBand(Decimal(8), None, Decimal("4.25"), Decimal("0.41")),
    ), mandatory_percent=Decimal("12.125"), mandatory_fixed_fee=Decimal("0.07"),
       mandatory_percent_cap=Decimal("0.55"))
    cost, target, discount = Decimal("2.113"), Decimal("0.173"), Decimal("25")
    policy_eligible = lambda cents: cents % 100 >= 90
    expected = None
    for announced_cents in range(10_000):
        if not policy_eligible(announced_cents):
            continue
        effective_cents = _half_up_fraction(Fraction(announced_cents) * Fraction(100 - discount) / 100)
        if _reference_exact_gain(cost, effective_cents, profile) >= Fraction(target):
            expected = announced_cents
            break
    result = PricingEngine.minimum_announced_price(
        cost, discount, "fixed", target, profile, rounding="ending_90"
    )
    assert not isinstance(result, MinimumPriceUnavailable)
    assert result.announced_price == Decimal(expected) / 100


def test_equivalent_zero_gain_strategies_choose_same_cent_price():
    cost = Decimal("16.712805309734513")
    profile = FeeProfile((FeeBand(Decimal(0), None, Decimal(10), Decimal(4)),))
    fixed = PricingEngine.calculate(cost, FixedGainParameters(Decimal(0)), profile=profile)
    markup = PricingEngine.calculate(cost, MarkupFeesParameters(Decimal(0)), profile=profile)
    inverse = PricingEngine.minimum_announced_price(cost, Decimal(0), "fixed", Decimal(0), profile)
    assert fixed.suggested_price == markup.suggested_price == inverse.announced_price == Decimal("23.02")


def test_maximum_discount_matches_independent_effective_cent_enumeration():
    profile = FeeProfile((
        FeeBand(Decimal(0), Decimal(15), Decimal(8), Decimal("0.20")),
        FeeBand(Decimal(15), None, Decimal(14), Decimal("0.35")),
    ), mandatory_percent=Decimal(3), mandatory_fixed_fee=Decimal("0.10"),
       mandatory_percent_cap=Decimal("0.70"))
    price_cents, cost, target = 2_500, Decimal("8.173"), Decimal("1.127")
    result = PricingEngine.maximum_discount(
        Decimal(price_cents) / 100, cost, "fixed", target, profile
    )
    max_ticks = -1
    denominator = 100_000_000
    for effective_cents in range(price_cents + 1):
        if _reference_exact_gain(cost, effective_cents, profile) < Fraction(target):
            continue
        # Largest 6-decimal percentage tick whose rounded effective price is >= this cent.
        ticks = ((2 * (price_cents - effective_cents) + 1) * denominator) // (2 * price_cents)
        max_ticks = max(max_ticks, min(denominator, ticks))
    assert result.maximum_discount_percent == Decimal(max_ticks).scaleb(-6)
