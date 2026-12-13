from collections.abc import Mapping

from fastapi import HTTPException

from app.core.dependencies import get_tenant_record, tenant_statement
from app.core.tenant_write import lock_company
from app.core.data_dependencies import active_product_summary, dependency_conflict, impact_snapshot
from app.db.pagination import paginate
from app.db.types import utc_now
from app.modules.audit.models import AuditEvent
from app.modules.pricing.models import PricingRule
from app.modules.pricing.schemas import PricingRuleRead
from app.modules.pricing.domain import StrategyParameters
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import decimal
from app.modules.pricing.validation import parse_strategy_parameters
from app.modules.pricing.serialization import serialize_pricing_result
from app.modules.pricing.serialization import serialize_strategy_parameters
from app.modules.pricing.commercial import (
    fee_profile,
    to_domain_profile,
)


def validate_rule(
    strategy: str,
    parameters: Mapping[str, object],
) -> StrategyParameters:
    try:
        return parse_strategy_parameters(strategy, parameters)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def audit(db, auth, rule, action, changes, request_id):
    db.add(AuditEvent(company_id=auth.company_id, actor_user_id=auth.user.id,
                      entity_type="pricing_rule", entity_id=rule.id, action=action,
                      changes=changes, request_id=request_id))


def clear_other_default(db, auth, rule, request_id):
    previous = db.scalar(tenant_statement(PricingRule, auth).where(PricingRule.is_default.is_(True),
        PricingRule.archived_at.is_(None), PricingRule.id != rule.id))
    if previous is not None:
        previous.is_default = False
        previous.version += 1
        audit(db, auth, previous, "update", {"is_default": {"before": True, "after": False}, "version": previous.version}, request_id)
        db.flush()  # Release unique slot before assigning it to the new rule.


def list_rules(db, auth, params, search=None, archived=False):
    statement = tenant_statement(PricingRule, auth).where(PricingRule.archived_at.is_not(None) if archived else PricingRule.archived_at.is_(None))
    if search:
        statement = statement.where(PricingRule.name.icontains(search, autoescape=True))
    return paginate(db, statement, params, PricingRuleRead, order_by=(PricingRule.name.asc(), PricingRule.id.asc()))


def create(db, auth, data, request_id):
    parameters = validate_rule(data.strategy_key, data.parameters)
    values = data.model_dump(exclude={"is_default"})
    values["parameters"] = serialize_strategy_parameters(parameters)
    lock_company(db, auth.company_id)
    rule = PricingRule(**values, company_id=auth.company_id, version=1, is_default=False)
    db.add(rule)
    db.flush()
    if data.is_default:
        clear_other_default(db, auth, rule, request_id)
        rule.is_default = True
    audit(
        db,
        auth,
        rule,
        "create",
        data.model_dump(mode="json")
        | {"parameters": values["parameters"], "version": 1},
        request_id,
    )
    db.commit()
    db.refresh(rule)
    return rule


def edit(db, auth, rule_id, data, request_id):
    lock_company(db, auth.company_id)
    rule = get_tenant_record(db, PricingRule, rule_id, auth)
    if data.expected_version != rule.version:
        raise HTTPException(409, "Rule changed; reload it before editing.")
    values = data.model_dump(exclude_unset=True, exclude={"expected_version", "expected_impact_revision"})
    operational_change = any(field in values for field in ("strategy_key", "parameters"))
    if operational_change:
        total, _, revision = impact_snapshot(db, auth.company_id, "pricing_rule", rule.id)
        if total and data.expected_impact_revision is None:
            raise HTTPException(409, "Confira os produtos afetados antes de salvar a alteração da regra.")
        if data.expected_impact_revision is not None and revision != data.expected_impact_revision:
            raise HTTPException(409, "Os produtos relacionados mudaram desde a conferência. Confira o impacto atualizado antes de salvar.")
    if rule.archived_at is not None and values.get("is_default") is True:
        raise HTTPException(409, "Restaure a regra antes de defini-la como padrão.")
    if "strategy_key" in values or "parameters" in values:
        parameters = validate_rule(
            values.get("strategy_key", rule.strategy_key),
            values.get("parameters", rule.parameters),
        )
        values["parameters"] = serialize_strategy_parameters(parameters)
    if values.get("is_default") is True and not rule.is_default:
        clear_other_default(db, auth, rule, request_id)
    changes = {}
    for field, value in values.items():
        before = getattr(rule, field)
        if before != value:
            changes[field] = {"before": before, "after": value}
            setattr(rule, field, value)
    if changes:
        rule.version += 1
        audit(db, auth, rule, "update", changes | {"version": rule.version}, request_id)
        db.commit()
        db.refresh(rule)
    return rule


def archive(db, auth, rule_id, archived, request_id):
    lock_company(db, auth.company_id)
    rule = get_tenant_record(db, PricingRule, rule_id, auth)
    if (rule.archived_at is not None) == archived:
        return rule
    if archived:
        total, dependents = active_product_summary(db, auth.company_id, "pricing_rule", rule.id)
        if total:
            raise HTTPException(409, dependency_conflict("pricing_rule", rule.id, rule.name, total, dependents))
    rule.archived_at = utc_now() if archived else None
    # Restoring never silently replaces the current default.
    rule.is_default = False
    rule.version += 1
    audit(db, auth, rule, "archive" if archived else "restore",
          {"archived": archived, "is_default": False, "version": rule.version}, request_id)
    db.commit()
    db.refresh(rule)
    return rule


def preview(db, auth, data):
    parameters = validate_rule(data.strategy_key, data.parameters)
    profile_record = fee_profile(db, auth)
    profile = (
        to_domain_profile(profile_record)
        if profile_record is not None
        else None
    )

    cost = (
        decimal(data.base_cost)
        if data.base_cost is not None
        else None
    )

    result = PricingEngine.calculate(cost, parameters, profile=profile)
    return serialize_pricing_result(result)
