"""Pure pricing domain. All decimals cross JSON boundaries as strings."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP, localcontext
from typing import Sequence
from app.modules.pricing.domain import (
    ConditionalExpense,
    FeeProfile,
)
from app.modules.pricing.money import (
    MAX_MONEY,
    commercial_round,
    decimal,
    money_round,
    money_text,
)
from app.modules.pricing.validation import (
    select_fee_band,
)
from app.modules.pricing.solver import (
    _band_cents,
    _first_gain_cents,
    _minimum_announced_cents,
    _resolve_commercial_price,
    effective_price,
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


class PricingEngine:
    @staticmethod
    def calculate(
        cost,
        strategy,
        parameters,
        *,
        profile: FeeProfile | None = None,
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

        if uses_profile:
            if profile is None:
                return result | {
                    "reason": "Perfil comercial indisponível."
                }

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
                profile,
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
        profile: FeeProfile,
    ) -> dict:
        raw = _resolve_commercial_price(
            cost,
            strategy,
            percentage,
            profile,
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
                profile,
                rounding=policy,
            )

        if final is None:
            return result | {
                "reason": "Nenhum preço atende à política de arredondamento."
            }

        settlement = PricingEngine.settlement(
            cost,
            final,
            profile,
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
    def settlement(
        cost,
        effective_price,
        profile: FeeProfile,
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ):
        cost, price = PricingEngine._cost(cost), decimal(effective_price)
        required_rate = profile.mandatory_percent
        required_fixed = profile.mandatory_fixed_fee
        cap = profile.mandatory_percent_cap
        selected = select_fee_band(profile.bands, price)

        commission_rate = selected.commission_percent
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
        for expense in conditional_expenses:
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
    def simulate(
        cost,
        announced_price,
        discount_percent,
        profile: FeeProfile,
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ):
        result = PricingEngine.settlement(PricingEngine._cost(cost),
            effective_price(announced_price, discount_percent),
            profile,
            conditional_expenses,
        )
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
    def minimum_announced_price(
        cost,
        discount_percent,
        goal_type,
        goal_value,
        profile: FeeProfile,
        *,
        rounding: str = "none",
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ):
        cost = PricingEngine._cost(cost)
        discount = decimal(discount_percent)
        if discount > 100:
            raise ValueError("Desconto deve estar entre 0% e 100%.")
        target = PricingEngine.target_gain(cost, goal_type, goal_value)
        max_cents = int(MAX_MONEY * 100)
        if rounding not in ROUNDINGS:
            raise ValueError("Arredondamento inválido.")
        for band in profile.bands:
            low, high = _band_cents(band, max_cents)
            while low <= high:
                effective_cents = _first_gain_cents(
                    cost,
                    band,
                    target,
                    low,
                    high,
                    profile,
                    conditional_expenses,
                )
                if effective_cents is None:
                    break
                effective = Decimal(effective_cents) / 100
                cents = _minimum_announced_cents(effective, discount, max_cents)
                announced = commercial_round(Decimal(cents) / 100, rounding)
                if announced > MAX_MONEY:
                    break
                applied = effective_price(announced, discount)
                if applied < effective or applied * 100 > high:
                    break
                promo = PricingEngine.simulate(
                    cost,
                    announced,
                    discount,
                    profile,
                    conditional_expenses,
                )
                if Decimal(promo["gain_after_all_conditional_expenses"]) >= target:
                    regular = PricingEngine.simulate(
                        cost,
                        announced,
                        Decimal(0),
                        profile,
                        conditional_expenses,
                    )
                    return {"status": "available", "reason": None, "goal_type": goal_type,
                            "goal_value": str(decimal(goal_value)), "target_gain": money_text(target),
                            "discount_percent": str(discount), "announced_price": money_text(announced),
                            "regular": regular, "promotion": promo}
                low = int(applied * 100) + 1
        return {"status": "unavailable", "reason": "Nenhuma faixa permite alcançar a meta.",
                "target_gain": str(target), "announced_price": None}

    @staticmethod
    def maximum_discount(
        announced_price,
        cost,
        goal_type,
        goal_value,
        profile: FeeProfile,
        *,
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ):
        price, cost = decimal(announced_price), PricingEngine._cost(cost)
        target = PricingEngine.target_gain(cost, goal_type, goal_value)
        max_cents = int(effective_price(price, Decimal(0)) * 100)
        for band in profile.bands:
            low, high = _band_cents(band, max_cents)
            while low <= high:
                effective_cents = _first_gain_cents(
                    cost,
                    band,
                    target,
                    low,
                    high,
                    profile,
                    conditional_expenses,
                )
                if effective_cents is None:
                    break
                # Search the API's actual 6-place percentage lattice. Decimal division at
                # the half-cent boundary can otherwise round the limit in either direction.
                first, last = 0, 100_000_000
                while first < last:
                    middle = (first + last + 1) // 2
                    if effective_price(price, Decimal(middle).scaleb(-6)) * 100 >= effective_cents:
                        first = middle
                    else:
                        last = middle - 1
                discount = Decimal(first).scaleb(-6)
                applied = int(effective_price(price, discount) * 100)
                if applied > high:
                    break
                result = PricingEngine.simulate(
                    cost,
                    price,
                    discount,
                    profile,
                    conditional_expenses,
                )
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


def _gain(receipt, cost):
    with localcontext() as context:
        context.prec = 60
        gain = money_round(receipt - cost)
    return gain if gain else Decimal("0.00")


def _percentage_fee(price, rate):
    with localcontext() as context:
        context.prec = 60
        return money_round(price * rate / 100)
