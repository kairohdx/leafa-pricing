"""Pure pricing domain. All decimals cross JSON boundaries as strings."""
from fractions import Fraction
from math import lcm
from collections.abc import Mapping
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, localcontext
from typing import Sequence
from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeBand,
)
from app.modules.pricing.money import (
    MAX_MONEY as MAX_MONEY,
    decimal as decimal,
    money_round as money_round,
    money_text as money_text,
    commercial_round as commercial_round,
)
from app.modules.pricing.validation import (
    parse_conditional_expense,
    parse_fee_band,
    select_fee_band,
    validate_fee_bands,
)

FIELDS = {
    "markup_percent": ("percentage",),
    "target_margin": ("margin",),
    "margin_fees": ("margin", "fees", "fixed_cost"),
    "markup_fees": ("percentage",),
    "cost_multiplier": ("multiplier",),
    "fixed_addition": ("addition",),
}
ROUNDINGS = {"none", "integer", "ending_90", "ending_99"}
MAX_MONEY = Decimal("92233720368547758.07")

#Adapter temporario
def _normalize_fee_bands(
    bands: Sequence[object],
) -> tuple[FeeBand, ...]:
    normalized: list[FeeBand] = []

    for band in bands:
        if isinstance(band, FeeBand):
            normalized.append(
                FeeBand(
                    minimum_price=decimal(band.minimum_price),
                    maximum_price=(
                        decimal(band.maximum_price)
                        if band.maximum_price is not None
                        else None
                    ),
                    commission_percent=decimal(
                        band.commission_percent
                    ),
                    fixed_fee=decimal(band.fixed_fee),
                )
            )

        elif isinstance(band, Mapping):
            normalized.append(parse_fee_band(band))

        else:
            normalized.append(
                FeeBand(
                    minimum_price=decimal(
                        _value(band, "minimum_price")
                    ),
                    maximum_price=(
                        decimal(maximum)
                        if (maximum := _value(
                            band, "maximum_price"
                        )) is not None
                        else None
                    ),
                    commission_percent=decimal(
                        _value(band, "commission_percent")
                    ),
                    fixed_fee=decimal(
                        _value(band, "fixed_fee")
                    ),
                )
            )

    return tuple(normalized)


def _normalize_conditional_expenses(
    expenses: Sequence[object],
) -> tuple[ConditionalExpense, ...]:
    normalized: list[ConditionalExpense] = []

    for expense in expenses:
        if isinstance(expense, ConditionalExpense):
            normalized.append(
                ConditionalExpense(
                    name=expense.name,
                    percent=decimal(expense.percent),
                    fixed_amount=decimal(expense.fixed_amount),
                    percent_cap=(
                        decimal(expense.percent_cap)
                        if expense.percent_cap is not None
                        else None
                    ),
                )
            )

        elif isinstance(expense, Mapping):
            normalized.append(parse_conditional_expense(expense))

        else:
            cap = _value(expense, "percent_cap")
            normalized.append(
                ConditionalExpense(
                    name=str(_value(expense, "name")),
                    percent=decimal(
                        _value(expense, "percent", Decimal(0))
                    ),
                    fixed_amount=decimal(
                        _value(expense, "fixed_amount", Decimal(0))
                    ),
                    percent_cap=(
                        decimal(cap) if cap is not None else None
                    ),
                )
            )

    return tuple(normalized)


def _requires_fee_profile(strategy, parameters):
    return (
        strategy == "markup_fees"
        or (
            strategy == "margin_fees"
            and parameters.get("fee_source") == "profile"
        )
    )

def _resolve_fields(strategy, parameters):
    required = set(FIELDS[strategy])
    optional = {"rounding"}

    if strategy == "margin_fees":
        optional.add("fee_source")

        source = parameters.get("fee_source", "manual")

        if source not in ("manual", "profile"):
            raise ValueError("Origem das taxas inválida.")

        if source == "profile":
            required = {"margin"}

    return required, optional


def validate(strategy, parameters):
    if strategy not in FIELDS:
        raise ValueError("Estratégia desconhecida.")
    if not isinstance(parameters, dict):
        raise ValueError("Parâmetros inválidos.")

    required, optional = _resolve_fields(strategy, parameters)

    if (required - parameters.keys() or parameters.keys() - required - optional):
        raise ValueError(
            "Parâmetros obrigatórios: "
            + ", ".join(sorted(required))
            + "; opcionais: "
            + ", ".join(sorted(optional))
        )

    values = {key: decimal(parameters[key]) for key in required}
    rounding = parameters.get("rounding", "none")
    if not isinstance(rounding, str) or rounding not in ROUNDINGS:
        raise ValueError("Arredondamento inválido.")
    if values.get("margin", Decimal(0)) + values.get("fees", Decimal(0)) >= 100:
        raise ValueError("Margem mais taxas deve ser menor que 100%.")
    if strategy == "cost_multiplier" and values["multiplier"] <= 0:
        raise ValueError("Multiplicador deve ser maior que zero.")
    return values, rounding


def commercial_round(value, policy):
    if policy == "none":
        return value.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    if policy == "integer":
        return value.to_integral_value(rounding=ROUND_CEILING).quantize(Decimal("0.01"))
    ending = Decimal("0.90") if policy == "ending_90" else Decimal("0.99")
    candidate = value // 1 + ending
    return candidate if candidate >= value else candidate + 1


def _commercial_target_gain(
    strategy: str,
    percentage: Decimal,
    cost: Decimal,
    price: Decimal,
    total_fees: Decimal,
) -> Decimal:
    rate = percentage / Decimal(100)

    if strategy == "margin_fees":
        return price * rate

    if strategy == "markup_fees":
        return (cost + total_fees) * rate

    raise ValueError(
        "Estratégia comercial inválida."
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


class PricingEngine:
    @staticmethod
    def calculate(
        cost,
        strategy,
        parameters,
        *,
        bands=None,
        mandatory_percent=Decimal(0),
        mandatory_fixed_fee=Decimal(0),
        mandatory_percent_cap=None,
    ):
        values, policy = validate(strategy, parameters)
        result = {"status": "unavailable", "reason": None, "base_cost": None,
                  "strategy_key": strategy, "parameters": dict(parameters),
                  "price_before_adjustment": None, "suggested_price": None, "adjustment": None, "details": {}}
        if cost is None:
            return result | {"reason": "Custo-base indisponível."}
        # Calculated costs can have more decimal places than user input.
        if not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0:
            raise ValueError("Custo-base inválido.")
        result["base_cost"] = str(cost)
        uses_profile = _requires_fee_profile(strategy, parameters)

        if uses_profile and not bands:
            return result | {
                "reason": "Perfil comercial indisponível."
            }

        if uses_profile:
            if cost > MAX_MONEY:
                return result | {
                    "reason": "Cálculo excede o limite monetário."
                }

            percentage = (
                values["margin"]
                if strategy == "margin_fees"
                else values["percentage"]
            )

            return PricingEngine._calculate_with_profile(
                cost,
                strategy,
                percentage,
                policy,
                result,
                bands,
                mandatory_percent,
                mandatory_fixed_fee,
                mandatory_percent_cap,
            )
        with localcontext() as context:
            context.prec = 50
            if strategy == "markup_percent":
                raw = cost * (1 + values["percentage"] / 100)
            elif strategy == "target_margin":
                raw = cost / (1 - values["margin"] / 100)
            elif strategy == "margin_fees":
                raw = (cost + values["fixed_cost"]) / (1 - (values["margin"] + values["fees"]) / 100)
            elif strategy == "cost_multiplier":
                raw = cost * values["multiplier"]
            else:
                raw = cost + values["addition"]
            if raw > MAX_MONEY or cost > MAX_MONEY:
                return result | {"reason": "Cálculo excede o limite monetário."}
            final = commercial_round(raw, policy)
            if final > MAX_MONEY:
                return result | {"reason": "Arredondamento excede o limite monetário."}
            fees = final * values.get("fees", Decimal(0)) / 100
            margin = ((final - cost - values.get("fixed_cost", Decimal(0)) - fees) / final * 100) if final else None
            return result | {"status": "available", "base_cost": str(cost),
                "price_before_adjustment": str(raw), "suggested_price": str(final),
                "adjustment": str(final - raw), "details": {"rounding": policy,
                "fees_amount": str(fees), "resulting_margin_percent": str(margin) if margin is not None else None}}

    @staticmethod
    def _calculate_with_profile(
        cost: Decimal,
        strategy: str,
        percentage: Decimal,
        policy: str,
        result: dict,
        bands,
        mandatory_percent: Decimal,
        mandatory_fixed_fee: Decimal,
        mandatory_percent_cap: Decimal | None,
    ) -> dict:
        profile_args = (
            bands,
            mandatory_percent,
            mandatory_fixed_fee,
            mandatory_percent_cap,
        )

        raw = _resolve_commercial_price(
            cost,
            strategy,
            percentage,
            *profile_args,
        )

        if raw is None:
            return result | {
                "reason": "Nenhuma faixa permite alcançar a meta."
            }

        final = raw

        if policy != "none":
            final = _resolve_commercial_price(
                cost,
                strategy,
                percentage,
                *profile_args,
                rounding=policy,
            )

        if final is None:
            return result | {
                "reason": "Nenhum preço atende à política de arredondamento."
            }

        settlement = PricingEngine.settlement(
            cost,
            final,
            *profile_args,
        )

        fees = Decimal(settlement["total_fees"])

        with localcontext() as context:
            context.prec = 60

            total_cost = cost + fees
            gain = final - total_cost

            margin = gain / final * 100 if final else None
            markup = gain / total_cost * 100 if total_cost else None

            target = _commercial_target_gain(
                strategy,
                percentage,
                cost,
                final,
                fees,
            )

            return result | {
                "status": "available",
                "price_before_adjustment": money_text(raw),
                "suggested_price": money_text(final),
                "adjustment": money_text(final - raw),
                "details": {
                    "rounding": policy,
                    "fee_source": "profile",
                    "fees_amount": money_text(fees),
                    "total_cost": str(total_cost),
                    "estimated_gain": money_text(gain),
                    "target_gain": str(target),
                    "resulting_margin_percent": (
                        str(margin) if margin is not None else None
                    ),
                    "resulting_markup_percent": (
                        str(markup) if markup is not None else None
                    ),
                    "fee_band": settlement["fee_band"],
                },
            }
    
    @staticmethod
    def effective_price(announced_price, discount_percent):
        price, discount = decimal(announced_price), decimal(discount_percent)
        if discount > 100:
            raise ValueError("Desconto deve estar entre 0% e 100%.")
        with localcontext() as context:
            context.prec = 50
            return (price * (100 - discount) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @staticmethod
    def settlement(cost, effective_price, bands, mandatory_percent=Decimal(0),
                   mandatory_fixed_fee=Decimal(0), mandatory_percent_cap=None,
                   conditional_expenses=()):
        cost, price = PricingEngine._cost(cost), decimal(effective_price)
        required_rate, required_fixed = decimal(mandatory_percent), decimal(mandatory_fixed_fee)
        cap = decimal(mandatory_percent_cap) if mandatory_percent_cap is not None else None
        normalized_bands = _normalize_fee_bands(bands)

        selected = select_fee_band(normalized_bands, price)

        commission_rate = selected.commission_percent
        if commission_rate + required_rate >= 100:
            raise ValueError("Taxas percentuais combinadas devem ser menores que 100%.")
        commission = _percentage_fee(price, commission_rate)
        mandatory_percent_fee = _percentage_fee(price, required_rate)
        if cap is not None:
            mandatory_percent_fee = min(mandatory_percent_fee, cap)
        fixed_fee = selected.fixed_fee
        total_fees = commission + fixed_fee + mandatory_percent_fee + required_fixed
        receipt = (price - total_fees).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        gain = _gain(receipt, cost)
        conditional = []
        conditional_total = Decimal(0)
        normalized_expenses = _normalize_conditional_expenses(
            conditional_expenses
        )
        for expense in normalized_expenses:
            name = expense.name
            rate = expense.percent
            fixed = expense.fixed_amount
            expense_cap = expense.percent_cap
            amount = _percentage_fee(price, rate)
            if expense_cap is not None:
                amount = min(amount, expense_cap)
            amount += fixed
            conditional_total += amount
            conditional.append({"name": name, "amount": str(amount),
                "gain_after_expense": money_text(_gain(receipt - amount, cost))})
        return {
            "effective_price": str(price),
            "fee_band": {
                "minimum_price": money_text(selected.minimum_price),
                "maximum_price": (
                    money_text(selected.maximum_price)
                    if selected.maximum_price is not None
                    else None
                ),
            },
            "commission": money_text(commission), "fixed_fee": money_text(fixed_fee),
            "mandatory_percent_fee": money_text(mandatory_percent_fee),
            "mandatory_fixed_fee": money_text(required_fixed), "total_fees": money_text(total_fees),
            "estimated_receipt": money_text(receipt), "estimated_gain": money_text(gain),
            "total_fees_with_conditional_expenses": money_text(total_fees + conditional_total),
            "conditional_expenses": conditional, "conditional_expenses_total": str(conditional_total),
            "gain_after_all_conditional_expenses": money_text(_gain(receipt - conditional_total, cost)),
        }

    @staticmethod
    def simulate(cost, announced_price, discount_percent, bands, mandatory_percent=Decimal(0),
                 mandatory_fixed_fee=Decimal(0), mandatory_percent_cap=None, conditional_expenses=()):
        result = PricingEngine.settlement(PricingEngine._cost(cost),
            PricingEngine.effective_price(announced_price, discount_percent), bands,
            mandatory_percent, mandatory_fixed_fee, mandatory_percent_cap, conditional_expenses)
        return {"announced_price": money_text(decimal(announced_price)),
                "discount_percent": str(decimal(discount_percent)), **result}

    @staticmethod
    def target_gain(cost, goal_type, goal_value):
        cost, value = PricingEngine._cost(cost), decimal(goal_value)
        if goal_type == "fixed":
            target = value
        elif goal_type == "markup_percent":
            with localcontext() as context:
                context.prec = 50
                target = cost * value / 100
        else:
            raise ValueError("Meta deve ser fixed ou markup_percent.")
        with localcontext() as context:
            context.prec = 60
            return target.quantize(Decimal("0.01"), rounding=ROUND_CEILING)

    @staticmethod
    def minimum_announced_price(cost, discount_percent, goal_type, goal_value, bands,
                                mandatory_percent=Decimal(0), mandatory_fixed_fee=Decimal(0),
                                mandatory_percent_cap=None, *, rounding="none",
                                conditional_expenses=()):
        cost = PricingEngine._cost(cost)
        discount = decimal(discount_percent)
        if discount > 100:
            raise ValueError("Desconto deve estar entre 0% e 100%.")
        target = PricingEngine.target_gain(cost, goal_type, goal_value)
        ordered = _validated_bands(bands, mandatory_percent)
        required_rate = decimal(mandatory_percent)
        required_fixed = decimal(mandatory_fixed_fee)
        cap = (
            decimal(mandatory_percent_cap)
            if mandatory_percent_cap is not None
            else None
        )
        max_cents = int(MAX_MONEY * 100)
        if rounding not in ROUNDINGS:
            raise ValueError("Arredondamento inválido.")
        profile_args = (required_rate, required_fixed, cap)
        normalized_expenses: tuple[ConditionalExpense, ...] | None = None
        for band in ordered:
            low, high = _band_cents(band, max_cents)
            while low <= high:
                if normalized_expenses is None:
                    normalized_expenses = _normalize_conditional_expenses(
                        conditional_expenses
                    )
                effective_cents = _first_gain_cents(cost, band, target, low, high, *profile_args,
                                                   normalized_expenses)
                if effective_cents is None:
                    break
                effective = Decimal(effective_cents) / 100
                cents = _minimum_announced_cents(effective, discount, max_cents)
                announced = commercial_round(Decimal(cents) / 100, rounding)
                if announced > MAX_MONEY:
                    break
                applied = PricingEngine.effective_price(announced, discount)
                if applied < effective or applied * 100 > high:
                    break
                promo = PricingEngine.simulate(cost, announced, discount, ordered, *profile_args,
                                               conditional_expenses=normalized_expenses)
                if Decimal(promo["gain_after_all_conditional_expenses"]) >= target:
                    regular = PricingEngine.simulate(cost, announced, Decimal(0), ordered, *profile_args,
                                                      conditional_expenses=normalized_expenses)
                    return {"status": "available", "reason": None, "goal_type": goal_type,
                            "goal_value": str(decimal(goal_value)), "target_gain": money_text(target),
                            "discount_percent": str(discount), "announced_price": money_text(announced),
                            "regular": regular, "promotion": promo}
                low = int(applied * 100) + 1
        return {"status": "unavailable", "reason": "Nenhuma faixa permite alcançar a meta.",
                "target_gain": str(target), "announced_price": None}

    @staticmethod
    def maximum_discount(announced_price, cost, goal_type, goal_value, bands,
                         mandatory_percent=Decimal(0), mandatory_fixed_fee=Decimal(0),
                         mandatory_percent_cap=None, *, conditional_expenses=()):
        price, cost = decimal(announced_price), PricingEngine._cost(cost)
        target = PricingEngine.target_gain(cost, goal_type, goal_value)
        ordered = _validated_bands(bands, mandatory_percent)
        required_rate = decimal(mandatory_percent)
        required_fixed = decimal(mandatory_fixed_fee)
        cap = (
            decimal(mandatory_percent_cap)
            if mandatory_percent_cap is not None
            else None
        )
        max_cents = int(PricingEngine.effective_price(price, Decimal(0)) * 100)
        profile_args = (required_rate, required_fixed, cap)
        normalized_expenses: tuple[ConditionalExpense, ...] | None = None
        for band in ordered:
            low, high = _band_cents(band, max_cents)
            while low <= high:
                if normalized_expenses is None:
                    normalized_expenses = _normalize_conditional_expenses(
                        conditional_expenses
                    )
                effective_cents = _first_gain_cents(cost, band, target, low, high, *profile_args,
                                                   normalized_expenses)
                if effective_cents is None:
                    break
                # Search the API's actual 6-place percentage lattice. Decimal division at
                # the half-cent boundary can otherwise round the limit in either direction.
                first, last = 0, 100_000_000
                while first < last:
                    middle = (first + last + 1) // 2
                    if PricingEngine.effective_price(price, Decimal(middle).scaleb(-6)) * 100 >= effective_cents:
                        first = middle
                    else:
                        last = middle - 1
                discount = Decimal(first).scaleb(-6)
                applied = int(PricingEngine.effective_price(price, discount) * 100)
                if applied > high:
                    break
                result = PricingEngine.simulate(cost, price, discount, ordered, *profile_args,
                                                conditional_expenses=normalized_expenses)
                if Decimal(result["gain_after_all_conditional_expenses"]) >= target:
                    return {"status": "available", "reason": None, "goal_type": goal_type,
                            "target_gain": str(target), "maximum_discount_percent": str(discount),
                            "simulation": result}
                low = applied + 1
        return {"status": "unavailable", "reason": "Nenhum desconto viável.",
                "target_gain": str(target), "maximum_discount_percent": None}

    @staticmethod
    def _cost(cost):
        if not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0 or cost > MAX_MONEY:
            raise ValueError("Custo-base inválido.")
        return cost


def _value(item, key, default=None):
    return item.get(key, default) if isinstance(item, dict) else getattr(item, key, default)


def money_round(value):
    with localcontext() as context:
        context.prec = 60
        return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def money_text(value):
    return format(money_round(Decimal(value)), ".2f")


def _gain(receipt, cost):
    with localcontext() as context:
        context.prec = 60
        gain = money_round(receipt - cost)
    return gain if gain else Decimal("0.00")


def _percentage_fee(price, rate):
    with localcontext() as context:
        context.prec = 60
        return money_round(price * rate / 100)


def _validated_bands(
    bands: Sequence[object],
    mandatory_percent: Decimal,
) -> tuple[FeeBand, ...]:
    if not bands:
        raise ValueError("Perfil sem faixas de taxas.")
    required_rate = decimal(mandatory_percent)
    normalized = _normalize_fee_bands(bands)
    return validate_fee_bands(
        normalized,
        required_rate,
    )


def _band_cents(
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


# Decimal percentages accept up to 12 fractional places. Divide by 100 to get a rate.
_RATE_DENOMINATOR = 10**14
_HALF_RATE = _RATE_DENOMINATOR // 2


def _floor_sum(n, rate, offset, modulus=_RATE_DENOMINATOR):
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


def _first_net_cents(low, high, rates, target):
    # The sum of separately rounded fees differs from the floor of their sum
    # by at most len(rates)-1. Use monotone bounds, then count rounding carries
    # to skip intervals that cannot reach the target. A single lucky cent must
    # not be lost when two fee components jump at the very next cent.
    rate = sum(rates)
    offset = len(rates) * _HALF_RATE
    max_carry = max(0, len(rates) - 1)

    def net(cents):
        return cents - (rate * cents + offset) // _RATE_DENOMINATOR

    def carries(start, end):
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
        rate = int(percent * (10**12))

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


def _first_gain_cents(
    cost: Decimal,
    band: FeeBand,
    target: Decimal,
    low: int,
    high: int,
    mandatory_percent: Decimal,
    mandatory_fixed_fee: Decimal,
    cap: Decimal | None,
    conditional_expenses: Sequence[ConditionalExpense],
) -> int | None:
    fixed = band.fixed_fee + mandatory_fixed_fee
    fees = [(band.commission_percent, None), (mandatory_percent, cap)]
    for expense in conditional_expenses:
        fixed += expense.fixed_amount
        fees.append((expense.percent, expense.percent_cap))
    capped_rates, boundaries = _split_capped_rates(fees, low, high)
    with localcontext() as context:
        context.prec = 60
        threshold = (cost + target + fixed) * 100 - Decimal("0.5")
        goal = (int(threshold.to_integral_value(rounding=ROUND_CEILING)) if target else
                int(threshold.to_integral_value(rounding=ROUND_FLOOR)) + 1)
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


def _resolve_commercial_price(
    cost: Decimal,
    strategy: str,
    percentage: Decimal,
    bands: Sequence[object],
    mandatory_percent: Decimal,
    mandatory_fixed_fee: Decimal,
    mandatory_percent_cap: Decimal | None,
    *,
    rounding: str = "none",
) -> Decimal | None:
    step, offset = _commercial_price_grid(rounding)
    retained_ratio = (
        1 - _commercial_margin_ratio(strategy, percentage))

    ordered = _validated_bands(bands, mandatory_percent)
    required_rate = decimal(mandatory_percent)
    required_fixed = decimal(mandatory_fixed_fee)
    cap = (
        decimal(mandatory_percent_cap)
        if mandatory_percent_cap is not None
        else None
    )

    max_cents = int(MAX_MONEY * 100)

    for band in ordered:
        low, high = _band_cents(band, max_cents)

        if low > high:
            continue

        fixed = (
            Fraction(cost)
            + Fraction(band.fixed_fee)
            + Fraction(required_fixed)
        ) * 100

        fees = [
            (band.commission_percent, None),
            (required_rate, cap),
        ]

        capped_rates, boundaries = _split_capped_rates(fees, low, high)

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

            found = _first_commercial_cents(
                low=left,
                high=right - 1,
                rates=rates,
                retained_ratio=retained_ratio,
                fixed_cost_cents=fixed + capped,
                step=step,
                offset=offset,
            )

            if found is not None:
                return Decimal(found) / 100

    return None

def _commercial_price_grid(
    rounding: str,
) -> tuple[int, int]:
    match rounding:
        case "none":
            return 1, 0

        case "integer":
            return 100, 0

        case "ending_90":
            return 100, 90

        case "ending_99":
            return 100, 99

        case _:
            raise ValueError("Arredondamento inválido.")

def _minimum_announced_cents(effective, discount, max_cents):
    low, high = 0, max_cents
    while low < high:
        mid = (low + high) // 2
        if PricingEngine.effective_price(Decimal(mid) / 100, discount) >= effective:
            high = mid
        else:
            low = mid + 1
    return low
