"""Coordinate pricing calculations over typed domain inputs and results."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Sequence
from app.modules.pricing.domain import (
    AvailablePricingResult,
    CommercialPricingDetails,
    CommercialStrategy,
    ConditionalExpense,
    ConditionalExpenseResult,
    CostMultiplierParameters,
    FeeBandBounds,
    FeeProfile,
    FixedGainParameters,
    GoalType,
    ManualMarginFeesParameters,
    MaximumDiscountAvailable,
    MaximumDiscountResult,
    MaximumDiscountUnavailable,
    MinimumAnnouncedPriceResult,
    MinimumPriceAvailable,
    MinimumPriceUnavailable,
    MarkupFeesParameters,
    MarkupPercentParameters,
    PricingResult,
    ProfileMarginFeesParameters,
    ROUNDING_POLICIES,
    RoundingPolicy,
    SettlementResult,
    SimplePricingDetails,
    SimulationResult,
    StrategyParameters,
    TargetMarginParameters,
    UnavailablePricingResult,
)
from app.modules.pricing.money import (
    MAX_MONEY,
    commercial_round,
    decimal,
    money_round,
)
from app.modules.pricing.validation import select_fee_band
from app.modules.pricing.solver import (
    band_cents,
    effective_price,
    first_gain_cents,
    minimum_announced_cents,
    resolve_commercial_price,
)

def _commercial_target_gain(
    strategy: CommercialStrategy,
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
        cost: Decimal | None,
        parameters: StrategyParameters,
        *,
        profile: FeeProfile | None = None,
    ) -> PricingResult:
        policy = parameters.rounding
        if cost is None:
            return UnavailablePricingResult(
                base_cost=None,
                parameters=parameters,
                reason="Custo-base indisponível.",
            )
        # Calculated costs can have more decimal places than user input.
        if not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0:
            raise ValueError("Custo-base inválido.")
        if isinstance(parameters, FixedGainParameters):
            if profile is None:
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason="Perfil comercial indisponível.",
                )
            if cost > MAX_MONEY:
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason="Cálculo excede o limite monetário.",
                )

            raw = PricingEngine.minimum_announced_price(
                cost, Decimal(0), "fixed", parameters.gain, profile,
            )
            if isinstance(raw, MinimumPriceUnavailable):
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason=raw.reason,
                )
            final = raw if policy == "none" else PricingEngine.minimum_announced_price(
                cost, Decimal(0), "fixed", parameters.gain, profile,
                rounding=policy,
            )
            if isinstance(final, MinimumPriceUnavailable):
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason=final.reason,
                )

            settlement = final.regular.settlement
            fees = money_round(settlement.total_fees)
            total_cost = cost + fees
            with localcontext() as context:
                context.prec = 60
                price = final.announced_price
                gain = settlement.estimated_gain
                return AvailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    price_before_adjustment=raw.announced_price,
                    suggested_price=price,
                    adjustment=price - raw.announced_price,
                    details=CommercialPricingDetails(
                        rounding=policy,
                        fees_amount=fees,
                        total_cost=total_cost,
                        estimated_gain=gain,
                        target_gain=final.target_gain,
                        resulting_margin_percent=(gain / price * 100 if price else None),
                        resulting_markup_percent=(gain / total_cost * 100 if total_cost else None),
                        fee_band=settlement.fee_band,
                    ),
                )
        if isinstance(
            parameters,
            (MarkupFeesParameters, ProfileMarginFeesParameters),
        ):
            if profile is None:
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason="Perfil comercial indisponível.",
                )

            if cost > MAX_MONEY:
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason="Cálculo excede o limite monetário.",
                )

            return PricingEngine._calculate_with_profile(
                cost,
                parameters,
                profile,
            )
        with localcontext() as context:
            context.prec = 50
            if isinstance(parameters, MarkupPercentParameters):
                raw = cost * (1 + parameters.percentage / 100)
            elif isinstance(parameters, TargetMarginParameters):
                raw = cost / (1 - parameters.margin / 100)
            elif isinstance(parameters, ManualMarginFeesParameters):
                raw = (cost + parameters.fixed_cost) / (
                    1 - (parameters.margin + parameters.fees) / 100
                )
            elif isinstance(parameters, CostMultiplierParameters):
                raw = cost * parameters.multiplier
            else:
                raw = cost + parameters.addition
            if raw > MAX_MONEY or cost > MAX_MONEY:
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason="Cálculo excede o limite monetário.",
                )
            final = commercial_round(raw, policy)
            if final > MAX_MONEY:
                return UnavailablePricingResult(
                    base_cost=cost,
                    parameters=parameters,
                    reason="Arredondamento excede o limite monetário.",
                )
            fees = (
                final * parameters.fees / 100
                if isinstance(parameters, ManualMarginFeesParameters)
                else Decimal(0)
            )
            fixed_cost = (
                parameters.fixed_cost
                if isinstance(parameters, ManualMarginFeesParameters)
                else Decimal(0)
            )
            margin = (
                (final - cost - fixed_cost - fees) / final * 100
                if final
                else None
            )
            return AvailablePricingResult(
                base_cost=cost,
                parameters=parameters,
                price_before_adjustment=raw,
                suggested_price=final,
                adjustment=final - raw,
                details=SimplePricingDetails(
                    rounding=policy,
                    fees_amount=fees,
                    resulting_margin_percent=margin,
                ),
            )

    @staticmethod
    def _calculate_with_profile(
        cost: Decimal,
        parameters: MarkupFeesParameters | ProfileMarginFeesParameters,
        profile: FeeProfile,
    ) -> PricingResult:
        policy = parameters.rounding
        percentage = (
            parameters.margin
            if isinstance(parameters, ProfileMarginFeesParameters)
            else parameters.percentage
        )
        strategy: CommercialStrategy = (
            "margin_fees"
            if isinstance(parameters, ProfileMarginFeesParameters)
            else "markup_fees"
        )
        raw = resolve_commercial_price(
            cost,
            strategy,
            percentage,
            profile,
        )

        if raw is None:
            return UnavailablePricingResult(
                base_cost=cost,
                parameters=parameters,
                reason="Nenhuma faixa permite alcançar a meta.",
            )

        final = raw

        if policy != "none":
            final = resolve_commercial_price(
                cost,
                strategy,
                percentage,
                profile,
                rounding=policy,
            )

        if final is None:
            return UnavailablePricingResult(
                base_cost=cost,
                parameters=parameters,
                reason="Nenhum preço atende à política de arredondamento.",
            )

        settlement = PricingEngine.settlement(
            cost,
            final,
            profile,
        )

        # Settlement historically exposes total_fees at cent precision.
        fees = money_round(settlement.total_fees)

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

            return AvailablePricingResult(
                base_cost=cost,
                parameters=parameters,
                price_before_adjustment=raw,
                suggested_price=final,
                adjustment=final - raw,
                details=CommercialPricingDetails(
                    rounding=policy,
                    fees_amount=fees,
                    total_cost=total_cost,
                    estimated_gain=gain,
                    target_gain=target,
                    resulting_margin_percent=margin,
                    resulting_markup_percent=markup,
                    fee_band=settlement.fee_band,
                ),
            )
    
    @staticmethod
    def settlement(
        cost: Decimal,
        effective_price: Decimal | str,
        profile: FeeProfile,
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ) -> SettlementResult:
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
        conditional: list[ConditionalExpenseResult] = []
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
            conditional.append(
                ConditionalExpenseResult(
                    name=name,
                    amount=amount,
                    gain_after_expense=_gain(receipt - amount, cost),
                )
            )
        return SettlementResult(
            effective_price=price,
            fee_band=FeeBandBounds(
                minimum_price=selected.minimum_price,
                maximum_price=selected.maximum_price,
            ),
            commission=commission,
            fixed_fee=fixed_fee,
            mandatory_percent_fee=mandatory_percent_fee,
            mandatory_fixed_fee=required_fixed,
            total_fees=total_fees,
            estimated_receipt=receipt,
            estimated_gain=gain,
            total_fees_with_conditional_expenses=total_fees + conditional_total,
            conditional_expenses=tuple(conditional),
            conditional_expenses_total=conditional_total,
            gain_after_all_conditional_expenses=_gain(
                receipt - conditional_total,
                cost,
            ),
        )

    @staticmethod
    def simulate(
        cost: Decimal,
        announced_price: Decimal | str,
        discount_percent: Decimal | str,
        profile: FeeProfile,
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ) -> SimulationResult:
        return SimulationResult(
            announced_price=decimal(announced_price),
            discount_percent=decimal(discount_percent),
            settlement=PricingEngine.settlement(
                PricingEngine._cost(cost),
                effective_price(announced_price, discount_percent),
                profile,
                conditional_expenses,
            ),
        )

    @staticmethod
    def exact_gain_after_expenses(
        cost: Decimal,
        settlement: SettlementResult,
    ) -> Decimal:
        cost = PricingEngine._cost(cost)
        with localcontext() as context:
            context.prec = 60
            return (
                settlement.estimated_receipt
                - cost
                - settlement.conditional_expenses_total
            )

    @staticmethod
    def target_gain(
        cost: Decimal,
        goal_type: GoalType,
        goal_value: Decimal,
    ) -> Decimal:
        cost, value = PricingEngine._cost(cost), decimal(goal_value)
        if goal_type == "fixed":
            target = value
        elif goal_type == "markup_percent":
            with localcontext() as context:
                context.prec = 50
                target = cost * value / 100
        else:
            raise ValueError("Meta deve ser fixed ou markup_percent.")
        return target

    @staticmethod
    def minimum_announced_price(
        cost: Decimal,
        discount_percent: Decimal | str,
        goal_type: GoalType,
        goal_value: Decimal,
        profile: FeeProfile,
        *,
        rounding: RoundingPolicy = "none",
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ) -> MinimumAnnouncedPriceResult:
        cost = PricingEngine._cost(cost)
        discount = decimal(discount_percent)
        if discount > 100:
            raise ValueError("Desconto deve estar entre 0% e 100%.")
        target = PricingEngine.target_gain(cost, goal_type, goal_value)
        max_cents = int(MAX_MONEY * 100)
        if rounding not in ROUNDING_POLICIES:
            raise ValueError("Arredondamento inválido.")
        for band in profile.bands:
            low, high = band_cents(band, max_cents)
            while low <= high:
                effective_cents = first_gain_cents(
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
                cents = minimum_announced_cents(
                    effective,
                    discount,
                    max_cents,
                )
                announced = commercial_round(Decimal(cents) / 100, rounding)
                if announced > MAX_MONEY:
                    break
                applied = effective_price(announced, discount)
                if applied < effective or applied * 100 > high:
                    break
                promotion = PricingEngine.simulate(
                    cost,
                    announced,
                    discount,
                    profile,
                    conditional_expenses,
                )
                if PricingEngine.exact_gain_after_expenses(
                    cost, promotion.settlement
                ) >= target:
                    regular = PricingEngine.simulate(
                        cost,
                        announced,
                        Decimal(0),
                        profile,
                        conditional_expenses,
                    )
                    return MinimumPriceAvailable(
                        goal_type=goal_type,
                        goal_value=decimal(goal_value),
                        target_gain=target,
                        discount_percent=discount,
                        announced_price=announced,
                        regular=regular,
                        promotion=promotion,
                    )
                low = int(applied * 100) + 1
        return MinimumPriceUnavailable(
            reason="Nenhuma faixa permite alcançar a meta.",
            target_gain=target,
        )

    @staticmethod
    def maximum_discount(
        announced_price: Decimal | str,
        cost: Decimal,
        goal_type: GoalType,
        goal_value: Decimal,
        profile: FeeProfile,
        *,
        conditional_expenses: Sequence[ConditionalExpense] = (),
    ) -> MaximumDiscountResult:
        price, cost = decimal(announced_price), PricingEngine._cost(cost)
        target = PricingEngine.target_gain(cost, goal_type, goal_value)
        max_cents = int(effective_price(price, Decimal(0)) * 100)
        for band in profile.bands:
            low, high = band_cents(band, max_cents)
            while low <= high:
                effective_cents = first_gain_cents(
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
                if PricingEngine.exact_gain_after_expenses(
                    cost, result.settlement
                ) >= target:
                    return MaximumDiscountAvailable(
                        goal_type=goal_type,
                        target_gain=target,
                        maximum_discount_percent=discount,
                        simulation=result,
                    )
                low = applied + 1
        return MaximumDiscountUnavailable(
            reason="Nenhum desconto viável.",
            target_gain=target,
        )

    @staticmethod
    def _cost(cost: Decimal) -> Decimal:
        if not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0 or cost > MAX_MONEY:
            raise ValueError("Custo-base inválido.")
        return cost


def _gain(receipt: Decimal, cost: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 60
        gain = money_round(receipt - cost)
    return gain if gain else Decimal("0.00")


def _percentage_fee(price: Decimal, rate: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 60
        return money_round(price * rate / 100)
