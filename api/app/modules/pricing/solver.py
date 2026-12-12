from collections.abc import Sequence
from decimal import (
    Decimal,
    ROUND_CEILING,
    ROUND_HALF_UP,
    localcontext,
)
from fractions import Fraction
from math import lcm

from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
    FeeProfile,
)
from app.modules.pricing.money import MAX_MONEY, decimal


# Decimal percentages accept up to 12 fractional places. The extra factor of
# 100 converts percentage points to a fractional rate in cent calculations.
_RATE_SCALE = 10**12
_RATE_DENOMINATOR = _RATE_SCALE * 100
_HALF_RATE = _RATE_DENOMINATOR // 2


def effective_price(
    announced_price: Decimal | str | int,
    discount_percent: Decimal | str | int,
) -> Decimal:
    price = decimal(announced_price)
    discount = decimal(discount_percent)
    if discount > 100:
        raise ValueError("Desconto deve estar entre 0% e 100%.")
    with localcontext() as context:
        context.prec = 50
        return (price * (100 - discount) / 100).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )


def _commercial_margin_ratio(
    strategy: str,
    percentage: Decimal,
) -> Fraction:
    rate = Fraction(percentage) / 100

    if strategy == "margin_fees":
        return rate

    if strategy == "markup_fees":
        return rate / (1 + rate)

    raise ValueError("Estratégia comercial inválida.")


def band_cents(
    band: FeeBand,
    max_cents: int,
) -> tuple[int, int]:
    low = int(band.minimum_price * 100)
    high = (
        min(max_cents, int(band.maximum_price * 100) - 1)
        if band.maximum_price is not None
        else max_cents
    )
    return low, high


def _floor_sum(
    n: int,
    rate: int,
    offset: int,
    modulus: int = _RATE_DENOMINATOR,
) -> int:
    """Sum floor((rate*i + offset)/modulus) for 0 <= i < n in logarithmic time."""
    total = 0
    while True:
        rate_div, rate = divmod(rate, modulus)
        offset_div, offset = divmod(offset, modulus)
        total += rate_div * n * (n - 1) // 2 + offset_div * n
        if rate * n + offset < modulus:
            return total
        n, offset = divmod(rate * n + offset, modulus)
        rate, modulus = modulus, rate


def _first_net_cents(
    low: int,
    high: int,
    rates: Sequence[int],
    target: int,
) -> int | None:
    # The sum of separately rounded fees differs from the floor of their sum
    # by at most len(rates)-1. Use monotone bounds, then count rounding carries
    # to skip intervals that cannot reach the target. A single lucky cent must
    # not be lost when two fee components jump at the very next cent.
    rate = sum(rates)
    offset = len(rates) * _HALF_RATE
    max_carry = max(0, len(rates) - 1)

    def net(cents: int) -> int:
        return cents - (rate * cents + offset) // _RATE_DENOMINATOR

    def carries(start: int, end: int) -> int:
        size = end - start + 1
        return _floor_sum(size, rate, rate * start + offset) - sum(
            _floor_sum(size, fee, fee * start + _HALF_RATE) for fee in rates
        )

    pending = [(low, high)]
    while pending:
        left, right = pending.pop()
        if left > right:
            continue
        if net(left) >= target:
            return left
        best = max(net(left), net(right))
        if best + max_carry < target:
            continue
        if best < target and carries(left, right) < target - best:
            continue
        if left == right:
            return left
        middle = (left + right) // 2
        pending.extend(((middle + 1, right), (left, middle)))
    return None


def _first_commercial_cents(
    low: int,
    high: int,
    rates: list[int],
    retained_ratio: Fraction,
    fixed_cost_cents: Fraction,
    *,
    step: int = 1,
    offset: int = 0,
) -> int | None:
    if step <= 0 or not 0 <= offset < step:
        raise ValueError("Progressão de preços inválida.")

    low = (low - offset + step - 1) // step
    high = (high - offset) // step

    if low > high:
        return None
    modulus = lcm(
        _RATE_DENOMINATOR,
        retained_ratio.denominator,
        fixed_cost_cents.denominator,
    )

    scale = modulus // _RATE_DENOMINATOR

    fee_rates = [rate * scale * step for rate in rates]

    fee_offsets = [rate * scale * offset + _HALF_RATE * scale for rate in rates]

    retained = int(retained_ratio * modulus)

    fixed = (int(fixed_cost_cents * modulus) - retained * offset)

    retained *= step

    net_rate = retained - sum(fee_rates)
    net_offset = -fixed - sum(fee_offsets)

    def lower_bound(cents: int) -> int:
        return (net_rate * cents + net_offset) // modulus

    def actual_net(index: int) -> int:
        return (
            (retained * index - fixed) // modulus
            - sum(
                (rate * index + fee_offset) // modulus
                for rate, fee_offset in zip(
                    fee_rates, fee_offsets
                )
            )
        )

    def carries(start: int, end: int) -> int:
        size = end - start + 1

        gross = _floor_sum(
            size,
            retained,
            retained * start - fixed,
            modulus,
        )

        fees = sum(
            _floor_sum(
                size,
                rate,
                rate * start + fee_offset,
                modulus,
            )
            for rate, fee_offset in zip(
                fee_rates, fee_offsets
            )
        )

        baseline = _floor_sum(
            size,
            net_rate,
            net_rate * start + net_offset,
            modulus,
        )

        return gross - fees - baseline

    pending = [(low, high)]

    while pending:
        left, right = pending.pop()

        if left > right:
            continue

        if actual_net(left) >= 0:
            return left * step + offset

        best = max(lower_bound(left), lower_bound(right),)

        if best + len(fee_rates) < 0:
            continue

        if best < 0 and carries(left, right) < -best:
            continue

        if left == right:
            continue

        middle = (left + right) // 2

        pending.extend(((middle + 1, right), (left, middle),))

    return None


def _split_capped_rates(
    fees: Sequence[tuple[Decimal, Decimal | None]],
    low: int,
    high: int,
) -> tuple[list[tuple[int, int | None, int | None]], list[int]]:
    capped_rates: list[tuple[int, int | None, int | None]] = []

    for percent, maximum in fees:
        rate = int(percent * _RATE_SCALE)

        if not rate:
            continue

        maximum = (
            int(maximum * 100)
            if maximum is not None
            else None
        )

        cap_start = (
            (
                maximum * _RATE_DENOMINATOR
                - _HALF_RATE
                + rate - 1
            ) // rate
            if maximum is not None
            else None
        )

        capped_rates.append((rate, cap_start, maximum))

    boundaries = [
        low,
        *sorted({
            start
            for _, start, amount in capped_rates
            if start is not None
            and amount is not None
            and low < start <= high
        }),
        high + 1,
    ]

    return capped_rates, boundaries


def first_gain_cents(
    cost: Decimal,
    band: FeeBand,
    target: Decimal,
    low: int,
    high: int,
    profile: FeeProfile,
    conditional_expenses: Sequence[ConditionalExpense],
) -> int | None:
    fixed = band.fixed_fee + profile.mandatory_fixed_fee
    fees = [
        (band.commission_percent, None),
        (profile.mandatory_percent, profile.mandatory_percent_cap),
    ]
    for expense in conditional_expenses:
        fixed += expense.fixed_amount
        fees.append((expense.percent, expense.percent_cap))
    capped_rates, boundaries = _split_capped_rates(fees, low, high)
    with localcontext() as context:
        context.prec = 60
        threshold = (cost + target + fixed) * 100
        goal = int(threshold.to_integral_value(rounding=ROUND_CEILING))
    for left, right in zip(boundaries, boundaries[1:]):
        rates = [rate for rate, start, _ in capped_rates if start is None or start > left]
        capped = sum(
            amount
            for _, start, amount in capped_rates
            if start is not None
            and amount is not None
            and start <= left
        )
        found = _first_net_cents(left, right - 1, rates, goal + capped)
        if found is not None:
            return found
    return None


def resolve_commercial_price(
    cost: Decimal,
    strategy: str,
    percentage: Decimal,
    profile: FeeProfile,
    *,
    rounding: str = "none",
) -> Decimal | None:
    grids = _commercial_price_grid(rounding)
    retained_ratio = (
        1 - _commercial_margin_ratio(strategy, percentage))

    max_cents = int(MAX_MONEY * 100)

    for band in profile.bands:
        low, high = band_cents(band, max_cents)

        if low > high:
            continue

        fixed = (
            Fraction(cost)
            + Fraction(band.fixed_fee)
            + Fraction(profile.mandatory_fixed_fee)
        ) * 100

        fees = [
            (band.commission_percent, None),
            (
                profile.mandatory_percent,
                profile.mandatory_percent_cap,
            ),
        ]

        capped_rates, boundaries = _split_capped_rates(fees, low, high)

        band_found: int | None = None
        for left, right in zip(
            boundaries, boundaries[1:]
        ):
            rates = [
                rate
                for rate, start, _ in capped_rates
                if start is None or start > left
            ]

            capped = sum(
                amount
                for _, start, amount in capped_rates
                if start is not None and start <= left
                and amount is not None
            )

            for step, offset in grids:
                found = _first_commercial_cents(
                    low=left,
                    high=right - 1,
                    rates=rates,
                    retained_ratio=retained_ratio,
                    fixed_cost_cents=fixed + capped,
                    step=step,
                    offset=offset,
                )
                if found is not None and (
                    band_found is None or found < band_found
                ):
                    band_found = found

        if band_found is not None:
            return Decimal(band_found) / 100

    return None


def _commercial_price_grid(
    rounding: str,
) -> tuple[tuple[int, int], ...]:
    match rounding:
        case "none":
            return ((1, 0),)

        case "integer":
            return ((100, 0),)

        case "ending_90":
            return tuple((100, offset) for offset in range(90, 100))

        case "ending_99":
            return ((100, 99),)

        case _:
            raise ValueError("Arredondamento inválido.")


def minimum_announced_cents(
    effective: Decimal,
    discount: Decimal,
    max_cents: int,
) -> int:
    low, high = 0, max_cents
    while low < high:
        mid = (low + high) // 2
        if effective_price(Decimal(mid) / 100, discount) >= effective:
            high = mid
        else:
            low = mid + 1
    return low
