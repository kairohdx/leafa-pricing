from decimal import Decimal, ROUND_CEILING, localcontext
from uuid import UUID

from app.modules.pricing.sales_calculation import (
    SalesCalculationResult,
)
from app.modules.pricing.domain import (
    CommercialPricingDetails,
    CostMultiplierParameters,
    FeeBandBounds,
    FixedAdditionParameters,
    FixedGainParameters,
    ManualMarginFeesParameters,
    MarkupFeesParameters,
    MarkupPercentParameters,
    MaximumDiscountUnavailable,
    MinimumPriceUnavailable,
    PricingResult,
    ProfileMarginFeesParameters,
    SettlementResult,
    SimulationResult,
    SimplePricingDetails,
    StrategyParameters,
    TargetMarginParameters,
    UnavailablePricingResult,
    MaximumDiscountResult,
    MinimumAnnouncedPriceResult,
    strategy_key_for,
)
from app.modules.pricing.money import money_text


def serialize_strategy_parameters(
    parameters: StrategyParameters,
) -> dict[str, str]:
    match parameters:
        case MarkupPercentParameters(percentage=percentage, rounding=rounding):
            serialized = {"percentage": str(percentage)}
        case TargetMarginParameters(margin=margin, rounding=rounding):
            serialized = {"margin": str(margin)}
        case ManualMarginFeesParameters(
            margin=margin,
            fees=fees,
            fixed_cost=fixed_cost,
            rounding=rounding,
        ):
            serialized = {
                "margin": str(margin),
                "fees": str(fees),
                "fixed_cost": str(fixed_cost),
                "fee_source": "manual",
            }
        case ProfileMarginFeesParameters(margin=margin, rounding=rounding):
            serialized = {"margin": str(margin), "fee_source": "profile"}
        case MarkupFeesParameters(percentage=percentage, rounding=rounding):
            serialized = {"percentage": str(percentage)}
        case CostMultiplierParameters(multiplier=multiplier, rounding=rounding):
            serialized = {"multiplier": str(multiplier)}
        case FixedAdditionParameters(addition=addition, rounding=rounding):
            serialized = {"addition": str(addition)}
        case FixedGainParameters(gain=gain, rounding=rounding):
            serialized = {"gain": str(gain)}
    serialized["rounding"] = rounding
    return serialized


def serialize_pricing_result(result: PricingResult) -> dict[str, object]:
    common: dict[str, object] = {
        "base_cost": (
            str(result.base_cost) if result.base_cost is not None else None
        ),
        "strategy_key": strategy_key_for(result.parameters),
        "parameters": serialize_strategy_parameters(result.parameters),
    }

    if isinstance(result, UnavailablePricingResult):
        return common | {
            "status": "unavailable",
            "reason": result.reason,
            "price_before_adjustment": None,
            "suggested_price": None,
            "adjustment": None,
            "details": {},
        }

    details: dict[str, object]
    if isinstance(result.details, SimplePricingDetails):
        details = {
            "rounding": result.details.rounding,
            "fees_amount": str(result.details.fees_amount),
            "resulting_margin_percent": (
                str(result.details.resulting_margin_percent)
                if result.details.resulting_margin_percent is not None
                else None
            ),
        }
    else:
        details = _serialize_commercial_details(result.details)
        if isinstance(result.parameters, FixedGainParameters):
            details["target_gain"] = _target_gain_text(result.details.target_gain)

    return common | {
        "status": "available",
        "reason": None,
        "price_before_adjustment": str(result.price_before_adjustment),
        "suggested_price": str(result.suggested_price),
        "adjustment": str(result.adjustment),
        "details": details,
    }


def _serialize_commercial_details(
    details: CommercialPricingDetails,
) -> dict[str, object]:
    return {
        "rounding": details.rounding,
        "fee_source": "profile",
        "fees_amount": money_text(details.fees_amount),
        "total_cost": str(details.total_cost),
        "estimated_gain": money_text(details.estimated_gain),
        "target_gain": str(details.target_gain),
        "resulting_margin_percent": (
            str(details.resulting_margin_percent)
            if details.resulting_margin_percent is not None
            else None
        ),
        "resulting_markup_percent": (
            str(details.resulting_markup_percent)
            if details.resulting_markup_percent is not None
            else None
        ),
        "fee_band": _serialize_fee_band(details.fee_band),
    }


def _serialize_fee_band(
    band: FeeBandBounds,
) -> dict[str, str | None]:
    return {
        "minimum_price": money_text(band.minimum_price),
        "maximum_price": (
            money_text(band.maximum_price)
            if band.maximum_price is not None
            else None
        ),
    }


def _target_gain_text(value: Decimal) -> str:
    # Preserve the existing two-decimal ceiling at the API boundary. Internal
    # eligibility checks retain the full target precision.
    with localcontext() as context:
        context.prec = 60
        return format(
            value.quantize(Decimal("0.01"), rounding=ROUND_CEILING),
            ".2f",
        )


def serialize_settlement_result(
    result: SettlementResult,
) -> dict[str, object]:
    return {
        "effective_price": str(result.effective_price),
        "fee_band": _serialize_fee_band(result.fee_band),
        "commission": money_text(result.commission),
        "fixed_fee": money_text(result.fixed_fee),
        "mandatory_percent_fee": money_text(result.mandatory_percent_fee),
        "mandatory_fixed_fee": money_text(result.mandatory_fixed_fee),
        "total_fees": money_text(result.total_fees),
        "estimated_receipt": money_text(result.estimated_receipt),
        "estimated_gain": money_text(result.estimated_gain),
        "total_fees_with_conditional_expenses": money_text(
            result.total_fees_with_conditional_expenses
        ),
        "conditional_expenses": [
            {
                "name": expense.name,
                "amount": str(expense.amount),
                "gain_after_expense": money_text(expense.gain_after_expense),
            }
            for expense in result.conditional_expenses
        ],
        "conditional_expenses_total": str(result.conditional_expenses_total),
        "gain_after_all_conditional_expenses": money_text(
            result.gain_after_all_conditional_expenses
        ),
    }


def serialize_simulation_result(
    result: SimulationResult,
) -> dict[str, object]:
    return {
        "announced_price": money_text(result.announced_price),
        "discount_percent": str(result.discount_percent),
    } | serialize_settlement_result(result.settlement)


def serialize_minimum_announced_price_result(
    result: MinimumAnnouncedPriceResult,
) -> dict[str, object]:
    if isinstance(result, MinimumPriceUnavailable):
        return {
            "status": "unavailable",
            "reason": result.reason,
            "target_gain": _target_gain_text(result.target_gain),
            "announced_price": None,
        }

    return {
        "status": "available",
        "reason": None,
        "goal_type": result.goal_type,
        "goal_value": str(result.goal_value),
        "target_gain": _target_gain_text(result.target_gain),
        "discount_percent": str(result.discount_percent),
        "announced_price": money_text(result.announced_price),
        "regular": serialize_simulation_result(result.regular),
        "promotion": serialize_simulation_result(result.promotion),
    }


def serialize_maximum_discount_result(
    result: MaximumDiscountResult,
) -> dict[str, object]:
    if isinstance(result, MaximumDiscountUnavailable):
        return {
            "status": "unavailable",
            "reason": result.reason,
            "target_gain": _target_gain_text(result.target_gain),
            "maximum_discount_percent": None,
        }

    return {
        "status": "available",
        "reason": None,
        "goal_type": result.goal_type,
        "target_gain": _target_gain_text(result.target_gain),
        "maximum_discount_percent": str(result.maximum_discount_percent),
        "simulation": serialize_simulation_result(result.simulation),
    }


def serialize_sales_calculation_result(
    result: SalesCalculationResult,
    line_ids: tuple[UUID, ...] | None = None,
) -> dict[str, object]:
    if line_ids is not None and len(line_ids) != len(result.lines):
        raise ValueError("Quantidade de IDs das linhas não corresponde ao cálculo.")

    serialized_lines: list[dict[str, object]] = []
    for index, line in enumerate(result.lines):
        if line.pricing.calculation is not None:
            pricing = serialize_pricing_result(line.pricing.calculation)
            pricing["status"] = line.pricing.status
            pricing["reason"] = line.pricing.reason
            pricing["suggested_price"] = (
                str(line.pricing.suggested_price)
                if line.pricing.suggested_price is not None
                else None
            )
        else:
            pricing = {
                "status": line.pricing.status,
                "reason": line.pricing.reason,
                "suggested_price": (
                    str(line.pricing.suggested_price)
                    if line.pricing.suggested_price is not None
                    else None
                ),
            }

        serialized_line: dict[str, object] = {
            "kind": line.kind,
            "quantity": str(line.quantity),
            "cost": dict(line.cost),
            "pricing": pricing,
            "suggested_total": (
                str(line.suggested_total)
                if line.suggested_total is not None
                else None
            ),
        }
        if line_ids is not None:
            serialized_line["line_id"] = str(line_ids[index])
        serialized_lines.append(serialized_line)

    return {
        "lines": serialized_lines,
        "cost_total": str(result.cost_total) if result.cost_total is not None else None,
        "suggested_total": (
            str(result.suggested_total)
            if result.suggested_total is not None
            else None
        ),
    }
