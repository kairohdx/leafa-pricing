"""Cost domain and tenant-scoped catalog adapter. Packages describe material quantities."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.core.dependencies import get_tenant_record, tenant_statement
from app.modules.materials.models import Material, MaterialPackage
from app.modules.products.models import Product, ProductMaterial
from app.modules.production.models import ProductProductionStage
from app.modules.units.models import UnitOfMeasure
from app.modules.units.conversion import convert


class CostEngine:
    @staticmethod
    def component(purchase_cost, purchase_quantity, consumed_quantity, purchase_unit, consumed_unit):
        if purchase_quantity <= 0 or consumed_quantity <= 0 or purchase_cost < 0:
            raise ValueError("Quantidade ou custo inválido.")
        with localcontext() as context:
            context.prec = 50
            converted = convert(consumed_quantity, consumed_unit, purchase_unit)
            return converted, purchase_cost * converted / purchase_quantity

    @staticmethod
    def total(costs):
        with localcontext() as context:
            context.prec = 50
            return sum(costs, Decimal(0)) if costs else None


def _money(value):
    with localcontext() as context:
        context.prec = 50
        return format(Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def material_cost(db, auth, material_id, quantity, unit_code):
    material = get_tenant_record(db, Material, material_id, auth)
    source = db.scalar(select(UnitOfMeasure).where(UnitOfMeasure.code == unit_code))
    target = db.scalar(select(UnitOfMeasure).where(UnitOfMeasure.code == material.purchase_unit_code))
    if source is None or target is None:
        raise ValueError("Unidade não encontrada.")
    converted, cost = CostEngine.component(material.purchase_cost, material.purchase_quantity, quantity, target, source)
    packages = list(db.scalars(tenant_statement(MaterialPackage, auth).where(
        MaterialPackage.material_id == material.id, MaterialPackage.archived_at.is_(None))))
    package_details = []
    for package in packages:
        package_unit = db.scalar(select(UnitOfMeasure).where(UnitOfMeasure.code == package.unit_code))
        _, package_cost = CostEngine.component(material.purchase_cost, material.purchase_quantity,
                                              package.quantity, target, package_unit)
        package_details.append({"id": str(package.id), "name": package.name,
                                "quantity": str(package.quantity), "unit_code": package.unit_code,
                                "cost": str(package_cost)})
    return {"material_id": str(material.id), "name": material.name, "quantity": str(quantity),
            "unit_code": unit_code, "purchase_unit_code": material.purchase_unit_code,
            "purchase_quantity": str(material.purchase_quantity), "purchase_cost": str(material.purchase_cost),
            "converted_quantity": str(converted), "cost": str(cost),
            "packages": package_details}


def product_cost(db, auth, product_id):
    get_tenant_record(db, Product, product_id, auth)
    components = list(db.scalars(tenant_statement(ProductMaterial, auth).where(ProductMaterial.product_id == product_id)))
    production_links = list(db.scalars(tenant_statement(ProductProductionStage, auth).where(
        ProductProductionStage.product_id == product_id).options(
            selectinload(ProductProductionStage.stage)).order_by(
                ProductProductionStage.created_at, ProductProductionStage.id)))
    with localcontext() as context:
        context.prec = 50
        production_rows = [{"production_stage_id": str(link.stage.id), "name": link.stage.name,
                            "description": link.stage.description, "quantity": str(link.quantity),
                            "cost_per_unit": str(link.stage.cost_per_unit),
                            "cost": str(link.stage.cost_per_unit * link.quantity)} for link in production_links]
    result = {"status": "unavailable", "reason": "Produto sem composição.", "base_cost": None, "components": []}
    try:
        rows = [material_cost(db, auth, c.material_id, c.quantity, c.unit_code) for c in components]
    except ValueError as error:
        return result | {"reason": str(error), "production_costs": production_rows}
    total = CostEngine.total([Decimal(row["cost"]) for row in rows]
                             + [Decimal(row["cost"]) for row in production_rows])
    if total is None:
        return result | {"production_costs": production_rows}
    return {"status": "available", "reason": None, "base_cost": str(total),
            "components": rows, "production_costs": production_rows}


def product_costs(db, auth, products):
    """Calculate many products with bounded queries; package detail is omitted for simulation."""
    from app.modules.materials.models import Material

    product_ids = [product.id for product in products]
    if not product_ids:
        return {}
    component_rows = list(db.scalars(tenant_statement(ProductMaterial, auth).where(
        ProductMaterial.product_id.in_(product_ids))))
    material_ids = {row.material_id for row in component_rows}
    materials = {row.id: row for row in db.scalars(tenant_statement(Material, auth).where(
        Material.id.in_(material_ids)))} if material_ids else {}
    units = {row.code: row for row in db.scalars(select(UnitOfMeasure))}
    stage_links = list(db.scalars(tenant_statement(ProductProductionStage, auth).where(
        ProductProductionStage.product_id.in_(product_ids)).options(
            selectinload(ProductProductionStage.stage)).order_by(
                ProductProductionStage.created_at, ProductProductionStage.id)))

    components_by_product = defaultdict(list)
    stages_by_product = defaultdict(list)
    for component in component_rows:
        components_by_product[component.product_id].append(component)
    for link in stage_links:
        stages_by_product[link.product_id].append(link)

    results = {}
    for product in products:
        component_details = []
        stage_details = []
        issues = []
        for component in components_by_product[product.id]:
            material = materials.get(component.material_id)
            source = units.get(component.unit_code)
            target = units.get(material.purchase_unit_code) if material else None
            if material is None:
                issues.append(f"Material {component.material_id} não encontrado.")
                continue
            if source is None or target is None:
                issues.append(f"Unidade não encontrada para {material.name}.")
                continue
            try:
                converted, amount = CostEngine.component(material.purchase_cost, material.purchase_quantity,
                                                         component.quantity, target, source)
            except ValueError as error:
                issues.append(f"{material.name}: {error}")
                continue
            component_details.append({"material_id": str(material.id), "name": material.name,
                                      "quantity": str(component.quantity), "unit_code": component.unit_code,
                                      "converted_quantity": str(converted), "cost": str(amount)})
        with localcontext() as context:
            context.prec = 50
            for link in stages_by_product[product.id]:
                amount = link.stage.cost_per_unit * link.quantity
                stage_details.append({"production_stage_id": str(link.stage.id), "name": link.stage.name,
                                      "quantity": str(link.quantity), "cost_per_unit": str(link.stage.cost_per_unit),
                                      "cost": str(amount)})
            material_total = CostEngine.total([Decimal(row["cost"]) for row in component_details]) or Decimal(0)
            production_total = CostEngine.total([Decimal(row["cost"]) for row in stage_details]) or Decimal(0)
            has_composition = bool(component_details or stage_details or issues)
            base_cost = material_total + production_total if has_composition and not issues else None
        if not has_composition:
            reason = "Produto sem composição."
        elif issues:
            reason = "Composição incompleta ou inválida."
        else:
            reason = None
        component_output = [{**row, "cost": _money(row["cost"])} for row in component_details]
        stage_output = [{**row, "cost_per_unit": _money(row["cost_per_unit"]),
                         "cost": _money(row["cost"])} for row in stage_details]
        results[product.id] = {
            "status": "available" if base_cost is not None else "unavailable",
            "reason": reason,
            "issues": issues,
            "material_cost": _money(material_total),
            "production_cost": _money(production_total),
            "base_cost": _money(base_cost) if base_cost is not None else None,
            "exact_base_cost": base_cost,
            "components": component_output,
            "production_stages": stage_output,
        }
    return results
