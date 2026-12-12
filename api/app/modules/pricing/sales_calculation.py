"""Apply a rule to captured costs, never reconstruct historical costs from the catalog."""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Literal, Protocol

from app.modules.pricing.domain import (
    AvailablePricingResult,
    FeeProfile,
    PricingResult,
    StrategyParameters,
    UnavailablePricingResult,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import MAX_MONEY, calculated_decimal
from app.modules.pricing.validation import (
    parse_fee_profile,
    parse_strategy_parameters,
)


class SaleLineInput(Protocol):
    kind: str
    quantity: Decimal
    unit_price_snapshot: Decimal | None


@dataclass(frozen=True, slots=True)
class SaleLinePricing:
    status: Literal["available", "unavailable"]
    reason: str | None
    suggested_price: Decimal | None
    calculation: PricingResult | None


@dataclass(frozen=True, slots=True)
class SaleLineCalculation:
    kind: str
    quantity: Decimal
    base_cost: Decimal | None
    cost: Mapping[str, object]
    pricing: SaleLinePricing
    suggested_total: Decimal | None


@dataclass(frozen=True, slots=True)
class SalesCalculationResult:
    lines: tuple[SaleLineCalculation, ...]
    cost_total: Decimal | None
    suggested_total: Decimal | None


def calculate(
    lines: Sequence[SaleLineInput],
    costs: Sequence[Mapping[str, object]],
    rule: Mapping[str, object] | None,
    profile: Mapping[str, object] | None = None,
) -> SalesCalculationResult:
    parameters: StrategyParameters | None = None
    parameter_error: str | None = None
    if rule:
        strategy = rule.get("strategy_key")
        raw_parameters = rule.get("parameters")
        if not isinstance(strategy, str) or not isinstance(raw_parameters, Mapping):
            parameter_error = "Parâmetros de precificação inválidos."
        else:
            try:
                parameters = parse_strategy_parameters(strategy, raw_parameters)
            except ValueError as error:
                parameter_error = str(error)

    domain_profile: FeeProfile | None = (
        parse_fee_profile(profile)
        if rule and profile is not None
        else None
    )
    with localcontext() as context:
        context.prec = 50
        rows: list[SaleLineCalculation] = []
        for line, captured in zip(lines, costs, strict=True):
            base_cost_raw = captured.get("base_cost")
            cost = (
                calculated_decimal(base_cost_raw)
                if base_cost_raw is not None
                else None
            )
            calculation: PricingResult | None = None
            captured_reason = captured.get("reason")
            reason = (
                captured_reason
                if isinstance(captured_reason, str)
                else "Selecione uma regra."
            )
            if rule:
                if parameters is None:
                    reason = (
                        parameter_error
                        or "Parâmetros de precificação inválidos."
                    )
                else:
                    try:
                        calculation = PricingEngine.calculate(
                            cost,
                            parameters,
                            profile=domain_profile,
                        )
                    except ValueError as error:
                        reason = str(error)

            if isinstance(calculation, AvailablePricingResult):
                suggested = calculation.suggested_price
                reason = None
                status: Literal["available", "unavailable"] = "available"
            elif isinstance(calculation, UnavailablePricingResult):
                suggested = None
                reason = calculation.reason
                status = "unavailable"
            else:
                suggested = None
                status = "unavailable"

            if line.kind == "service":
                suggested = line.unit_price_snapshot
                reason = "Preço cadastrado do serviço; custo indisponível."
                status = "available" if suggested is not None else "unavailable"
                calculation = None

            if (
                suggested is not None
                and suggested > Decimal("9223372036854.775807")
            ):
                suggested = None
                status = "unavailable"
                reason = "Preço excede o limite de armazenamento unitário."

            total = (
                (suggested * line.quantity).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP,
                )
                if suggested is not None
                else None
            )
            if total is not None and total > MAX_MONEY:
                total = None
                status = "unavailable"
                reason = "Total excede o limite monetário."

            rows.append(
                SaleLineCalculation(
                    kind=line.kind,
                    quantity=line.quantity,
                    base_cost=cost,
                    cost=captured,
                    pricing=SaleLinePricing(
                        status=status,
                        reason=reason,
                        suggested_price=suggested,
                        calculation=calculation,
                    ),
                    suggested_total=total,
                )
            )

        cost_total = _total(rows, "cost")
        suggested_total = _total(rows, "suggested")
        return SalesCalculationResult(
            lines=tuple(rows),
            cost_total=cost_total,
            suggested_total=suggested_total,
        )


def _total(
    rows: Sequence[SaleLineCalculation],
    field: Literal["cost", "suggested"],
) -> Decimal | None:
    values: list[Decimal] = []
    for row in rows:
        if field == "cost":
            if row.base_cost is None:
                return None
            values.append(row.base_cost * row.quantity)
        else:
            if row.suggested_total is None:
                return None
            values.append(row.suggested_total)

    amount = sum(values, Decimal(0)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    return amount if rows and amount <= MAX_MONEY else None
