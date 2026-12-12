"""Dependency-free benchmark harness for TECH-01.1.

Run from api/: python doc/audits/benchmark_pricing_solver.py
Results are validated before timing and after each timed invocation.
"""
from __future__ import annotations

import platform
import statistics
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.modules.pricing.domain import (
    AvailablePricingResult,
    FeeBand,
    FeeProfile,
    FixedGainParameters,
    MarkupFeesParameters,
    UnavailablePricingResult,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import MAX_MONEY, commercial_round
from app.modules.pricing.solver import (
    _first_commercial_cents,
    _first_net_cents,
    resolve_commercial_price,
)


def measure(label, operation, validate, *, repeats=9):
    result = operation()
    validate(result)
    samples = []
    for _ in range(repeats):
        started = perf_counter()
        result = operation()
        samples.append((perf_counter() - started) * 1000)
        validate(result)
    ordered = sorted(samples)
    print(
        f"{label}: median={statistics.median(samples):.3f} ms, "
        f"min={ordered[0]:.3f} ms, max={ordered[-1]:.3f} ms, n={repeats}"
    )


def available(result):
    assert isinstance(result, AvailablePricingResult), result
    assert result.suggested_price is not None


def unavailable(result):
    assert isinstance(result, UnavailablePricingResult), result
    assert result.reason


def nonnegative(result):
    available(result)
    assert result.details.estimated_gain >= 0


def legacy_ending_round(value: Decimal, ending: str) -> Decimal:
    """Pre-TECH-01.1 semantics retained only to compare timing and output."""
    suffix = Decimal("0.90") if ending == "ending_90" else Decimal("0.99")
    candidate = value // 1 + suffix
    return candidate if candidate >= value else candidate + 1


def main():
    print(f"Python {sys.version.split()[0]} | {platform.platform()} | Decimal precision=28")

    normal = FeeProfile((FeeBand(Decimal(0), None, Decimal(10), Decimal(4)),))
    capped = FeeProfile(
        (FeeBand(Decimal(0), None, Decimal("12.5"), Decimal("3.40")),),
        mandatory_percent=Decimal(18),
        mandatory_fixed_fee=Decimal("2.25"),
        mandatory_percent_cap=Decimal("8.00"),
    )
    many_bands = FeeProfile(tuple(
        FeeBand(Decimal(i * 100), Decimal((i + 1) * 100), Decimal(5 + i % 10), Decimal(i % 4))
        for i in range(10)
    ) + (FeeBand(Decimal(1000), None, Decimal(12), Decimal(4)),))
    near_100 = FeeProfile(
        (FeeBand(Decimal(0), None, Decimal("99.999999"), Decimal(0)),)
    )

    direct = lambda: PricingEngine.calculate(
        Decimal("47.83"), MarkupFeesParameters(Decimal(25)), profile=normal)
    fixed = lambda: PricingEngine.calculate(
        Decimal("47.83"), FixedGainParameters(Decimal("20")), profile=capped)
    ten_bands = lambda: PricingEngine.calculate(
        Decimal("89.99"), MarkupFeesParameters(Decimal(35)), profile=many_bands)
    multiple_band_walk = lambda: PricingEngine.calculate(
        Decimal("9000"), MarkupFeesParameters(Decimal(0)), profile=many_bands)
    high_rate_viable = lambda: PricingEngine.calculate(
        Decimal("1"), MarkupFeesParameters(Decimal(0)), profile=near_100)
    impossible = lambda: PricingEngine.calculate(
        MAX_MONEY, FixedGainParameters(Decimal(1)), profile=normal)
    max_discount = lambda: PricingEngine.maximum_discount(
        Decimal("120.00"), Decimal("41.27"), "fixed", Decimal("15"), capped)
    ending_solver_old_grid = lambda: _first_commercial_cents(
        low=0,
        high=100_000,
        rates=[10_000_000_000_000],
        retained_ratio=Fraction(4, 5),
        fixed_cost_cents=Fraction(Decimal("47.83") + Decimal(4)) * 100,
        step=100,
        offset=90,
    )
    ending_solver_new_grid = lambda: resolve_commercial_price(
        Decimal("47.83"), "markup_fees", Decimal(25), normal, rounding="ending_90")

    measure("direct profile, ordinary price", direct, available)
    measure("fixed gain with percentage cap", fixed, nonnegative)
    measure("11-band profile, ordinary starting cost", ten_bands, available)
    measure("solver traverses 10 bands before viable open band", multiple_band_walk,
            lambda result: (
                available(result),
                assert_band(result, Decimal(1000)),
            ))
    measure("viable 99.999999% commission", high_rate_viable, available)
    measure("broad cent interval through MAX_MONEY", lambda: _first_net_cents(
        0, int(MAX_MONEY * 100), [10_000_000_000_000, 5_000_000_000_000], 100),
        lambda result: (_ for _ in ()).throw(AssertionError("no solution")) if result is None else None)
    measure("no solution at MAX_MONEY cap", impossible, unavailable)
    measure("maximum discount search", max_discount,
            lambda result: assert_discount_is_safe(result, Decimal("120"), Decimal("41.27"), capped, Decimal("15")))
    measure("old ending_90 exact-suffix solver grid", ending_solver_old_grid,
            lambda cents: assert_legacy_grid_price(cents, normal, Decimal("47.83"), Decimal("25")))
    measure("new ending_90 eligible-cent solver grid", ending_solver_new_grid,
            lambda price: assert_new_grid_price(price, normal, Decimal("47.83"), Decimal("25")))

    sample = Decimal("32.91")
    for policy in ("ending_90", "ending_99"):
        expected = sample if policy == "ending_90" else Decimal("32.99")
        assert commercial_round(sample, policy) == expected
        assert legacy_ending_round(sample, policy) == (
            Decimal("33.90") if policy == "ending_90" else Decimal("32.99")
        )
        measure(f"old ending conversion {policy}", lambda p=policy: legacy_ending_round(sample, p),
                lambda value, e=(Decimal("33.90") if policy == "ending_90" else Decimal("32.99")): assert_equal(value, e))
        measure(f"new ending conversion {policy}", lambda p=policy: commercial_round(sample, p),
                lambda value, e=expected: assert_equal(value, e))


def assert_equal(actual, expected):
    assert actual == expected, (actual, expected)


def assert_band(result, minimum):
    assert result.details.fee_band.minimum_price == minimum


def _markup_gain(price, cost, profile):
    settlement = PricingEngine.settlement(cost, price, profile)
    return settlement.estimated_receipt - cost, settlement.total_fees


def assert_legacy_grid_price(cents, profile, cost, markup):
    assert cents is not None and cents % 100 == 90
    price = Decimal(cents) / 100
    gain, fees = _markup_gain(price, cost, profile)
    assert gain >= (cost + fees) * markup / 100


def assert_new_grid_price(price, profile, cost, markup):
    assert price is not None
    assert int(price * 100) % 100 >= 90
    gain, fees = _markup_gain(price, cost, profile)
    assert gain >= (cost + fees) * markup / 100


def assert_discount_is_safe(result, announced, cost, profile, target):
    assert result.maximum_discount_percent is not None
    settlement = result.simulation.settlement
    exact_gain = settlement.estimated_receipt - cost - settlement.conditional_expenses_total
    assert exact_gain >= target
    next_tick = result.maximum_discount_percent + Decimal("0.000001")
    if next_tick <= 100:
        next_result = PricingEngine.simulate(cost, announced, next_tick, profile).settlement
        next_gain = next_result.estimated_receipt - cost - next_result.conditional_expenses_total
        assert next_gain < target


if __name__ == "__main__":
    main()
