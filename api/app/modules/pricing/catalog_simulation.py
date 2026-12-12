from collections.abc import Sequence
from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.dependencies import tenant_statement
from app.modules.pricing.costs import product_costs
from app.modules.pricing.domain import (
    AvailablePricingResult,
    ConditionalExpense,
    CostMultiplierParameters,
    FeeProfile,
    FixedAdditionParameters,
    FixedGainParameters,
    ManualMarginFeesParameters,
    MarkupFeesParameters,
    MarkupPercentParameters,
    ProfileMarginFeesParameters,
    RoundingPolicy,
    GoalType,
    UnavailablePricingResult,
    TargetMarginParameters,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.models import PricingRule
from app.modules.pricing.simulation_schemas import (
    CatalogSimulationRequest,
    ConditionalScenario,
    PricingOverride,
)
from app.modules.products.models import Product
from app.modules.pricing.commercial import (
    fee_profile,
    to_domain_profile,
)
from app.modules.pricing.validation import (
    parse_conditional_expense,
    parse_strategy_parameters,
)
from app.modules.pricing.serialization import (
    serialize_maximum_discount_result,
    serialize_minimum_announced_price_result,
    serialize_simulation_result,
)
from app.modules.pricing.money import money_round, money_text


def _price_result(
    cost: Decimal | None,
    rule: PricingRule | None,
    profile: FeeProfile | None,
) -> Decimal | None:
    if cost is None or rule is None:
        return None

    if rule.archived_at is not None:
        return None

    try:
        parameters = parse_strategy_parameters(
            rule.strategy_key,
            rule.parameters,
        )
        result = PricingEngine.calculate(cost, parameters, profile=profile)
    except ValueError:
        return None

    return (
        result.suggested_price
        if isinstance(result, AvailablePricingResult)
        else None
    )


def _conditional_simulations(
    cost: Decimal,
    announced: Decimal,
    discount: Decimal,
    profile: FeeProfile,
    scenarios: Sequence[ConditionalScenario],
) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    for scenario in scenarios:
        expenses: tuple[ConditionalExpense, ...] = tuple(
            parse_conditional_expense(expense.model_dump())
            for expense in scenario.expenses
        )
        result = PricingEngine.simulate(
            cost,
            announced,
            discount,
            profile,
            expenses,
        )
        results.append({
            "name": scenario.name,
            **serialize_simulation_result(result),
        })
    return results


def _rule_simulation_options(
    rule: PricingRule | None,
    override: PricingOverride | None,
    reference: Decimal | None,
    cost: Decimal | None,
    profile: FeeProfile | None,
) -> tuple[RoundingPolicy, tuple[GoalType, Decimal] | None]:
    """Return the announced-price rounding and the rule's measurable unit gain."""
    if override is not None:
        key, raw_parameters = override.strategy_key, override.parameters
    elif rule is not None and rule.archived_at is None:
        key, raw_parameters = rule.strategy_key, rule.parameters
    else:
        return "none", None
    try:
        parameters = parse_strategy_parameters(key, raw_parameters)
    except ValueError:
        return "none", None

    if isinstance(parameters, FixedAdditionParameters):
        return parameters.rounding, ("fixed", parameters.addition)
    if isinstance(parameters, FixedGainParameters):
        return parameters.rounding, ("fixed", parameters.gain)
    if isinstance(parameters, MarkupPercentParameters):
        return parameters.rounding, ("markup_percent", parameters.percentage)
    if (
        isinstance(parameters, CostMultiplierParameters)
        and parameters.multiplier >= 1
    ):
        return parameters.rounding, (
            "markup_percent",
            (parameters.multiplier - 1) * 100,
        )

    if isinstance(parameters, MarkupFeesParameters):
        if reference is None or cost is None or profile is None:
            return parameters.rounding, None

        settlement = PricingEngine.settlement(cost, reference, profile)

        total_cost = cost + money_round(settlement.total_fees)

        goal = PricingEngine.target_gain(
            total_cost,
            "markup_percent",
            parameters.percentage,
        )

        return parameters.rounding, ("fixed", goal)
    if isinstance(
        parameters,
        (
            TargetMarginParameters,
            ManualMarginFeesParameters,
            ProfileMarginFeesParameters,
        ),
    ) and reference is not None and cost is not None:
        # Keep the gain implied by the margin at the rule price, before promotions.
        goal = PricingEngine.target_gain(
            Decimal(reference),
            "markup_percent",
            parameters.margin,
        )
        return parameters.rounding, ("fixed", goal)
    return parameters.rounding, None


def simulate_batch(db, auth, request: CatalogSimulationRequest):
    ids = [entry.product_id for entry in request.products]
    products = list(db.scalars(tenant_statement(Product, auth).where(
        Product.id.in_(ids)).options(selectinload(Product.pricing_rule))))
    by_id = {product.id: product for product in products}
    costs = product_costs(db, auth, products)
    profile_record = fee_profile(db, auth)
    profile = (
        to_domain_profile(profile_record)
        if profile_record is not None
        else None
    )
    expenses: tuple[ConditionalExpense, ...] = tuple(
        parse_conditional_expense(expense.model_dump())
        for expense in request.applied_expenses
    )
    result_items = []

    for input_row in request.products:
        product = by_id.get(input_row.product_id)
        if product is None:
            result_items.append({"product_id": input_row.product_id, "product_name": None,
                "status": "unavailable", "reason": "Produto não encontrado nesta empresa.",
                "costs": None, "pricing_rule_id": None, "reference_price": None,
                "announced_price_used": str(input_row.announced_price) if input_row.announced_price is not None else None,
                "scenarios": [], "recommendation": None, "discount_limits": None})
            continue
        cost_data = costs[product.id]
        base_cost = cost_data["exact_base_cost"]
        reference_price = _price_result(base_cost, product.pricing_rule, profile,)
        override_price = None
        override_reason = None
        override = request.pricing_override
        if base_cost is not None and override is not None:
            try:
                parameters = parse_strategy_parameters(
                    override.strategy_key,
                    override.parameters,
                )
                override_result = PricingEngine.calculate(
                    base_cost,
                    parameters,
                    profile=profile,
                )
                if isinstance(override_result, AvailablePricingResult):
                    override_price = override_result.suggested_price
                elif isinstance(override_result, UnavailablePricingResult):
                    override_reason = override_result.reason
            except ValueError as error:
                override_reason = str(error)
        announced = input_row.announced_price
        price_source = "request" if announced is not None else None
        if announced is None and override_price is not None:
            announced, price_source = override_price, "temporary_pricing_override"
        if announced is None and reference_price is not None:
            announced, price_source = reference_price, "product_pricing_rule"

        reason = cost_data["reason"]
        if reason is None and profile is None:
            reason = "Perfil de taxas do TikTok Shop não configurado."
        elif reason is None and announced is None:
            if product.pricing_rule_id is None and request.pricing_override is None:
                reason = "Produto sem regra de precificação; informe uma regra temporária ou preço anunciado."
            else:
                reason = override_reason or "Não foi possível calcular o preço de referência."

        scenarios = []
        recommendation = None
        limits = None
        target_amount = None
        if base_cost is not None and profile is not None and announced is not None:
            try:
                rounding, rule_goal = _rule_simulation_options(product.pricing_rule, request.pricing_override,
                    override_price if override_price is not None else reference_price,
                    base_cost,
                    profile,
                )
                if request.target_gain is not None:
                    goal = (request.target_gain.kind, request.target_gain.value)
                elif request.pricing_override is not None or request.use_rule_target:
                    goal = rule_goal
                else:
                    goal = None
                if goal is not None:
                    target_amount = PricingEngine.target_gain(base_cost, *goal)
                for discount in request.discounts:
                    simulation = PricingEngine.simulate(
                        base_cost,
                        announced,
                        discount,
                        profile,
                        expenses,
                    )
                    base_result = serialize_simulation_result(simulation)
                    base_result["price_source"] = price_source
                    base_result["meets_target"] = (
                        PricingEngine.exact_gain_after_expenses(
                            base_cost, simulation.settlement
                        )
                        >= target_amount
                        if target_amount is not None
                        else None
                    )
                    base_result["conditional_scenarios"] = _conditional_simulations(
                        base_cost, announced, discount, profile, request.conditional_scenarios)
                    scenarios.append(base_result)
                if request.calculate_limits:
                    limits = {
                        "break_even": serialize_maximum_discount_result(
                            PricingEngine.maximum_discount(
                                announced,
                                base_cost,
                                "fixed",
                                Decimal(0),
                                profile,
                                conditional_expenses=expenses,
                            )
                        )
                    }
                    if goal is not None:
                        limits["target_gain"] = serialize_maximum_discount_result(
                            PricingEngine.maximum_discount(
                                announced,
                                base_cost,
                                *goal,
                                profile,
                                conditional_expenses=expenses,
                            )
                        )
                has_requested_target = request.target_gain is not None
                has_temporary_rule_target = (
                    request.pricing_override is not None and rule_goal is not None
                )
                if goal is not None and (
                    has_requested_target or has_temporary_rule_target
                ):
                    recommendation = serialize_minimum_announced_price_result(
                        PricingEngine.minimum_announced_price(
                            base_cost,
                            request.promotion_discount_percent,
                            *goal,
                            profile,
                            rounding=rounding,
                            conditional_expenses=expenses,
                        )
                    )
            except ValueError as error:
                reason = str(error)
                scenarios = []
        status = "available" if scenarios else "unavailable"
        if cost_data["status"] == "unavailable":
            status, reason = "unavailable", cost_data["reason"]
        result_items.append({
            "product_id": product.id, "product_name": product.name,
            "status": status, "reason": reason,
            "costs": {"material_cost": cost_data["material_cost"],
                      "production_cost": cost_data["production_cost"],
                      "total_cost": cost_data["base_cost"],
                      "components": cost_data["components"],
                      "production_stages": cost_data["production_stages"],
                      "issues": cost_data["issues"]},
            "pricing_rule_id": product.pricing_rule_id,
            "reference_price": money_text(reference_price) if reference_price is not None else None,
            "override_price": money_text(override_price) if override_price is not None else None,
            "announced_price_used": str(announced) if announced is not None else None,
            "scenarios": scenarios, "recommendation": recommendation,
            "discount_limits": limits,
            "target_gain": money_text(target_amount) if target_amount is not None else None,
        })
    return {"marketplace_profile_id": profile_record.id if profile_record else None,
            "marketplace_key": "tiktok_shop", "items": result_items}


def catalog_summary(db, auth, params, reference_discount=Decimal("25"), search=None):
    statement = tenant_statement(Product, auth).where(Product.archived_at.is_(None))
    if search:
        statement = statement.where(Product.name.icontains(search, autoescape=True)
                                    | Product.sku.icontains(search, autoescape=True))
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    products = list(db.scalars(statement.options(selectinload(Product.pricing_rule)).order_by(
        Product.name.asc(), Product.id.asc()).offset(params.offset).limit(params.page_size)))
    costs = product_costs(db, auth, products)
    profile_record = fee_profile(db, auth)
    profile = (
        to_domain_profile(profile_record)
        if profile_record is not None
        else None
    )
    rows = []
    for product in products:
        data = costs[product.id]
        base_cost = data["exact_base_cost"]
        ref_price = _price_result(base_cost, product.pricing_rule, profile,)
        gain, discount_gain = None, None
        reason = data["reason"]
        if reason is None:
            if profile is None:
                reason = "Perfil de taxas do TikTok Shop não configurado."
            elif ref_price is None:
                reason = "Produto sem regra de precificação ativa ou regra inválida."
            else:
                try:
                    standard = PricingEngine.simulate(
                        base_cost,
                        ref_price,
                        Decimal(0),
                        profile,
                    )
                    discounted = PricingEngine.simulate(
                        base_cost,
                        ref_price,
                        reference_discount,
                        profile,
                    )
                    gain = money_text(standard.settlement.estimated_gain)
                    discount_gain = money_text(
                        discounted.settlement.estimated_gain
                    )
                except ValueError as error:
                    reason = str(error)
        rows.append({"product_id": product.id, "product_name": product.name, "sku": product.sku,
            "status": "available" if gain is not None else "unavailable", "reason": reason,
            "material_cost": data["material_cost"], "production_cost": data["production_cost"],
            "total_cost": data["base_cost"],
            "reference_price": (
                money_text(ref_price) if ref_price is not None else None
            ),
            "standard_gain": gain, "reference_discount_percent": str(reference_discount),
            "reference_discount_gain": discount_gain})
    return {"items": rows, "total": total, "page": params.page, "page_size": params.page_size,
            "total_pages": (total + params.page_size - 1) // params.page_size,
            "has_next": params.page < (total + params.page_size - 1) // params.page_size,
            "has_previous": params.page > 1 and total > 0}
