from decimal import Decimal, localcontext

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.dependencies import tenant_statement
from app.core.tenant_write import lock_company
from app.db.types import utc_now
from app.modules.materials import service as materials_service
from app.modules.materials.models import Material
from app.modules.pricing.catalog_simulation import _price_result
from app.modules.pricing.costs import CostEngine, product_costs
from app.modules.pricing.commercial import (
    fee_profile,
    to_domain_profile,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import money_text
from app.modules.pricing.domain import AvailablePricingResult
from app.modules.pricing.serialization import (
    serialize_pricing_result,
    serialize_simulation_result,
)
from app.modules.pricing.validation import parse_strategy_parameters
from app.modules.pricing.solver import effective_price
from app.modules.pricing.models import PricingRule
from app.modules.production import service as production_service
from app.modules.production.models import ProductionStage, ProductProductionStage
from app.modules.products import service as products_service
from app.modules.products.models import Product, ProductMaterial
from app.modules.products.operational_schemas import (
    OperationalMaterialSummary, OperationalProductSummary, OperationalStageSummary,
)
from app.modules.products.schemas import ProductRead
from app.modules.sales.models import SaleLine
from app.modules.units.models import UnitOfMeasure


def _field_error(code, *field):
    raise RequestValidationError([{"loc": ("body", *field), "type": code}])


def _by_id(db, auth, model, ids):
    if not ids:
        return {}
    return {row.id: row for row in db.scalars(tenant_statement(model, auth).where(model.id.in_(ids)))}


def _units(db, codes):
    if not codes:
        return {}
    return {row.code: row for row in db.scalars(select(UnitOfMeasure).where(UnitOfMeasure.code.in_(codes)))}


def _load_dependencies(db, auth, data, current=None):
    """Validate the full composition before constructing or changing persistent rows."""
    material_ids = {row.material_id for row in data.materials}
    stage_ids = {row.production_stage_id for row in data.production_stages}
    materials = _by_id(db, auth, Material, material_ids)
    stages = _by_id(db, auth, ProductionStage, stage_ids)
    codes = {row.unit_code for row in data.materials} | {row.purchase_unit_code for row in materials.values()}
    units = _units(db, codes)
    current_materials = {row.material_id: row for row in current.materials} if current else {}
    used_materials, used_stages = set(), set()
    for index, link in enumerate(data.materials):
        field = ("materials", index, "material_id")
        material = materials.get(link.material_id)
        if material is None:
            _field_error("not_found", *field)
        if link.material_id in used_materials:
            _field_error("duplicate", *field)
        used_materials.add(link.material_id)
        if material.archived_at is not None:
            old = current_materials.get(link.material_id)
            if old is None or (old.quantity, old.unit_code) != (link.quantity, link.unit_code):
                _field_error("archived", *field)
        unit, purchase_unit = units.get(link.unit_code), units.get(material.purchase_unit_code)
        if unit is None or purchase_unit is None or unit.dimension_id != purchase_unit.dimension_id:
            _field_error("incompatible_unit", "materials", index, "unit_code")

    for index, link in enumerate(data.production_stages):
        field = ("production_stages", index, "production_stage_id")
        if link.production_stage_id not in stages:
            _field_error("not_found", *field)
        stage = stages[link.production_stage_id]
        old = {row.production_stage_id: row for row in current.production_stages}.get(link.production_stage_id) if current else None
        if stage.archived_at is not None and (old is None or old.quantity != link.quantity):
            _field_error("archived", *field)
        if link.production_stage_id in used_stages:
            _field_error("duplicate", *field)
        used_stages.add(link.production_stage_id)

    rule = None
    if data.pricing_rule_id is not None:
        rule = db.scalar(tenant_statement(PricingRule, auth).where(PricingRule.id == data.pricing_rule_id))
        if rule is None:
            _field_error("not_found", "pricing_rule_id")
        if rule.archived_at is not None and (current is None or rule.id != current.pricing_rule_id):
            _field_error("archived", "pricing_rule_id")
    return materials, stages, units, rule


def _product_for_write(db, auth, product_id):
    product = db.scalar(tenant_statement(Product, auth).where(Product.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(404, "Produto não encontrado.")
    return product


def _sync_links(collection, requested, model, company_id, key):
    current = {getattr(row, key): row for row in collection}
    for link in requested:
        values = link.model_dump()
        existing = current.pop(values[key], None)
        if existing is None:
            collection.append(model(company_id=company_id, **values))
        else:
            for field, value in values.items():
                if getattr(existing, field) != value:
                    setattr(existing, field, value)
    for link in current.values():
        collection.remove(link)


def _snapshot(product):
    return {
        "name": product.name,
        "sku": product.sku,
        "description": product.description,
        "pricing_rule_id": str(product.pricing_rule_id) if product.pricing_rule_id else None,
        "materials": [
            {"material_id": str(row.material_id), "unit_code": row.unit_code, "quantity": str(row.quantity)}
            for row in sorted(product.materials, key=lambda row: row.material_id)
        ],
        "production_stages": [
            {"production_stage_id": str(row.production_stage_id), "quantity": str(row.quantity)}
            for row in sorted(product.production_stages, key=lambda row: row.production_stage_id)
        ],
    }


def sku_available(db, auth, sku, exclude_product_id=None):
    if not sku:
        return True
    query = select(Product.id).where(Product.company_id == auth.company_id,
        Product.archived_at.is_(None), Product.sku == sku)
    if exclude_product_id is not None:
        query = query.where(Product.id != exclude_product_id)
    return db.scalar(query.limit(1)) is None


def _sku_conflict():
    raise HTTPException(409, {"code": "sku_in_use", "message": "Este SKU já está em uso por outro produto ativo.",
        "field_errors": [{"field": "sku", "code": "sku_in_use"}],
        "details": {"type": "sku_in_use", "field": "sku"}})


def _write_product(db, auth, data, request_id, product_id=None):
    lock_company(db, auth.company_id)
    record = _product_for_write(db, auth, product_id) if product_id is not None else None
    # SKU uniqueness applies to active products. Archived products may be
    # edited to use a SKU that is currently assigned to an active product;
    # restoration performs the definitive conflict check.
    if (record is None or record.archived_at is None) and not sku_available(db, auth, data.sku, product_id):
        _sku_conflict()
    _load_dependencies(db, auth, data, record)
    fields = data.model_dump(exclude={"materials", "production_stages"})
    before = _snapshot(record) if record is not None else None
    if record is None:
        record = Product(company_id=auth.company_id, **fields)
        db.add(record)
    else:
        for field, value in fields.items():
            setattr(record, field, value)
    _sync_links(record.materials, data.materials, ProductMaterial, auth.company_id, "material_id")
    _sync_links(record.production_stages, data.production_stages, ProductProductionStage,
                auth.company_id, "production_stage_id")
    db.flush()
    after = _snapshot(record)
    if before is None:
        return products_service.finish(db, auth, record, "create", after, request_id)
    changes = {field: {"before": before[field], "after": after[field]}
               for field in after if before[field] != after[field]}
    if changes:
        record.updated_at = utc_now()
        return products_service.finish(db, auth, record, "update", changes, request_id)
    return products_service.detail(db, auth, record.id)


def write_product(db, auth, data, request_id, product_id=None):
    try:
        return _write_product(db, auth, data, request_id, product_id)
    except IntegrityError:
        db.rollback()
        archived_target = product_id is not None and db.scalar(tenant_statement(Product, auth).where(
            Product.id == product_id, Product.archived_at.is_not(None)).limit(1)) is not None
        if data.sku and not archived_target and not sku_available(db, auth, data.sku, product_id):
            _sku_conflict()
        raise HTTPException(409, {"code": "integrity_conflict",
            "message": "O produto não pôde ser salvo porque os dados entraram em conflito.",
            "details": {"type": "integrity_conflict"}}) from None


def _referenced_products(db, auth, ids):
    if not ids:
        return set()
    return set(db.scalars(select(SaleLine.product_id).where(
        SaleLine.company_id == auth.company_id, SaleLine.product_id.in_(ids)).distinct()))


def delete_product(db, auth, product_id, request_id):
    lock_company(db, auth.company_id)
    record = _product_for_write(db, auth, product_id)
    conflict = "Este produto está vinculado a vendas e não pode ser excluído."
    if _referenced_products(db, auth, [product_id]):
        raise HTTPException(409, conflict)
    products_service.audit(db, auth, record, "delete", _snapshot(record), request_id)
    db.delete(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, conflict) from None


def preview_product(db, auth, data):
    current = products_service.detail(db, auth, data.product_id) if data.product_id is not None else None
    materials, stages, units, rule = _load_dependencies(db, auth, data, current)
    material_rows, stage_rows, material_costs, production_costs = [], [], [], []
    for link in data.materials:
        material = materials[link.material_id]
        _, amount = CostEngine.component(material.purchase_cost, material.purchase_quantity,
                                         link.quantity, units[material.purchase_unit_code], units[link.unit_code])
        material_costs.append(amount)
        material_rows.append({"material_id": link.material_id, "cost": money_text(amount)})
    with localcontext() as context:
        context.prec = 50
        for link in data.production_stages:
            amount = stages[link.production_stage_id].cost_per_unit * link.quantity
            production_costs.append(amount)
            stage_rows.append({"production_stage_id": link.production_stage_id, "cost": money_text(amount)})
    material_total = CostEngine.total(material_costs) or Decimal(0)
    production_total = CostEngine.total(production_costs) or Decimal(0)
    total = CostEngine.total(material_costs + production_costs)
    profile_record = fee_profile(db, auth)
    profile = (
        to_domain_profile(profile_record)
        if profile_record is not None
        else None
    )
    reference = None
    pricing_detail = None
    settlement_detail = None
    if total is not None and rule is not None and rule.archived_at is None:
        try:
            parameters = parse_strategy_parameters(rule.strategy_key, rule.parameters)
            pricing_result = PricingEngine.calculate(total, parameters, profile=profile)
            pricing_detail = serialize_pricing_result(pricing_result)
            if isinstance(pricing_result, AvailablePricingResult):
                reference = pricing_result.suggested_price
                if profile is not None:
                    settlement = serialize_simulation_result(
                        PricingEngine.simulate(total, reference, Decimal(0), profile)
                    )
                    settlement_detail = {
                        key: settlement[key]
                        for key in (
                            "commission", "fixed_fee", "mandatory_percent_fee",
                            "mandatory_fixed_fee", "total_fees", "estimated_gain",
                        )
                    }
        except ValueError:
            pass
    gain = None
    if total is None:
        reason = "Adicione materiais ou custos de produção para calcular o custo do produto."
    elif rule is None or rule.archived_at is not None:
        reason = "Selecione uma regra de preço para calcular o preço de referência."
    elif reference is None:
        reason = "Não foi possível calcular o preço com os dados atuais. Confira os custos e a regra de preço."
    else:
        if profile is None:
            reason = "Configure as taxas da sua loja para calcular o ganho estimado por venda."
        else:
            try:
                settlement_result = PricingEngine.simulate(
                    total, reference, Decimal(0), profile
                ).settlement
                gain = money_text(settlement_result.estimated_gain)
                reason = None
            except ValueError:
                reason = "Não foi possível calcular o preço com os dados atuais. Confira os custos e a regra de preço."
    return {
        "material_cost": money_text(material_total),
        "production_cost": money_text(production_total),
        "total_cost": money_text(total) if total is not None else None,
        "reference_price": (
            money_text(reference) if reference is not None else None
        ),
        "effective_price": money_text(effective_price(reference, data.discount)) if reference is not None else None,
        "estimated_gain": gain,
        "reason": reason,
        "materials": material_rows,
        "production_stages": stage_rows,
        "pricing": pricing_detail,
        "settlement": settlement_detail,
    }


def list_products(db, auth, params, search, archived):
    page = products_service.list_products(db, auth, params, search, archived)
    costs = product_costs(db, auth, page.items)
    rules = _by_id(db, auth, PricingRule, {row.pricing_rule_id for row in page.items if row.pricing_rule_id is not None})
    referenced = _referenced_products(db, auth, [row.id for row in page.items])
    profile_record = fee_profile(db, auth)
    profile = (
        to_domain_profile(profile_record)
        if profile_record is not None
        else None
    )
    items = []
    for product in page.items:
        cost = costs[product.id]
        reference_price = _price_result(
            cost["exact_base_cost"],
            rules.get(product.pricing_rule_id),
            profile,
        )
        items.append(OperationalProductSummary(**product.model_dump(), total_cost=cost["base_cost"],
            reference_price=(
                money_text(reference_price)
                if reference_price is not None
                else None
            ),
            can_delete=product.id not in referenced))
    return {"items": items, "total": page.total, "page": page.page, "page_size": page.page_size}


def product_detail(db, auth, product_id):
    record = products_service.detail(db, auth, product_id)
    material_ids = [row.material_id for row in record.materials]
    materials = _by_id(db, auth, Material, material_ids)
    rule = _by_id(db, auth, PricingRule, [record.pricing_rule_id]) if record.pricing_rule_id else {}
    return {
        **ProductRead.model_validate(record).model_dump(),
        "material_records": [materials[material_id] for material_id in material_ids],
        "pricing_rule": rule.get(record.pricing_rule_id),
    }


def _product_counts(db, auth, model, column, ids):
    if not ids:
        return {}
    query = select(column, func.count()).join(Product, Product.id == model.product_id).where(
        model.company_id == auth.company_id, Product.company_id == auth.company_id,
        Product.archived_at.is_(None), column.in_(ids)).group_by(column)
    return dict(db.execute(query).tuples().all())


def _unit_cost(data, unit):
    _, cost = CostEngine.component(data.purchase_cost, data.purchase_quantity, Decimal(1), unit, unit)
    # Unit prices can be smaller than a cent. Preserve the calculated precision.
    return format(cost, "f")


def preview_material(db, data):
    unit = _units(db, {data.purchase_unit_code}).get(data.purchase_unit_code)
    if unit is None:
        _field_error("unknown_unit", "purchase_unit_code")
    return {"unit_cost": _unit_cost(data, unit)}


def list_materials(db, auth, params, search, archived):
    page = materials_service.list_materials(db, auth, params, search, archived)
    counts = _product_counts(db, auth, ProductMaterial, ProductMaterial.material_id, [row.id for row in page.items])
    units = _units(db, {row.purchase_unit_code for row in page.items})
    return {
        "items": [OperationalMaterialSummary(**row.model_dump(), product_count=counts.get(row.id, 0),
                                             unit_cost=_unit_cost(row, units[row.purchase_unit_code]))
                  for row in page.items],
        "total": page.total,
        "page": page.page,
        "page_size": page.page_size,
    }


def list_stages(db, auth, params, search, archived=False):
    page = production_service.list_stages(db, auth, params, search, archived)
    counts = _product_counts(db, auth, ProductProductionStage, ProductProductionStage.production_stage_id,
                             [row.id for row in page.items])
    return {
        "items": [OperationalStageSummary(**row.model_dump(), product_count=counts.get(row.id, 0)) for row in page.items],
        "total": page.total,
        "page": page.page,
        "page_size": page.page_size,
    }
