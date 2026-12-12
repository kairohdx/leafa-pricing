"""Standalone, dependency-free timing harness for TECH-01.

Run from api/: python doc/audits/benchmark_pricing_solver.py
Times are diagnostic, not a CI performance threshold.
"""
from __future__ import annotations

import platform
import statistics
import sys
from decimal import Decimal
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.modules.pricing.domain import (
    FeeBand,
    FeeProfile,
    FixedGainParameters,
    MarkupFeesParameters,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import MAX_MONEY
from app.modules.pricing.solver import _first_net_cents


def measure(label, operation, *, repeats=9):
    operation()  # warmup/import/cache exclusion
    samples = []
    for _ in range(repeats):
        started = perf_counter()
        operation()
        samples.append((perf_counter() - started) * 1000)
    ordered = sorted(samples)
    print(
        f"{label}: median={statistics.median(samples):.3f} ms, "
        f"min={ordered[0]:.3f} ms, max={ordered[-1]:.3f} ms, n={repeats}"
    )


def main():
    print(f"Python {sys.version.split()[0]} | {platform.platform()} | Decimal default precision=28")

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

    measure("direct profile strategy, ordinary price", lambda: PricingEngine.calculate(
        Decimal("47.83"), MarkupFeesParameters(Decimal(25)), profile=normal))
    measure("fixed gain, cap present", lambda: PricingEngine.calculate(
        Decimal("47.83"), FixedGainParameters(Decimal("20")), profile=capped))
    measure("10 commercial bands, band transition path", lambda: PricingEngine.calculate(
        Decimal("89.99"), MarkupFeesParameters(Decimal(35)), profile=many_bands))
    measure("near-100% combined percent rate (99.999999%)", lambda: _first_net_cents(
        1, 2_000_000, [99_999_999_000_000], 100))
    measure("broad integer interval (MAX_MONEY cents), low target", lambda: _first_net_cents(
        0, int(MAX_MONEY * 100), [10_000_000_000_000, 5_000_000_000_000], 100))
    measure("impossible at MAX_MONEY cap", lambda: PricingEngine.calculate(
        MAX_MONEY, FixedGainParameters(Decimal(1)), profile=normal))
    measure("maximum discount search", lambda: PricingEngine.maximum_discount(
        Decimal("120.00"), Decimal("41.27"), "fixed", Decimal("15"), capped))


if __name__ == "__main__":
    main()
