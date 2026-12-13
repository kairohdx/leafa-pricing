from hashlib import sha256
from fastapi import HTTPException
from sqlalchemy import String, cast, func, literal, select, union_all

from app.modules.materials.models import Material
from app.modules.pricing.models import PricingRule
from app.modules.products.models import Product, ProductMaterial
from app.modules.production.models import ProductionStage, ProductProductionStage


def active_product_query(company_id, kind, entity_id):
    if kind == "material":
        query = select(Product.id, Product.name).join(ProductMaterial, ProductMaterial.product_id == Product.id).where(
            Product.company_id == company_id, Product.archived_at.is_(None),
            ProductMaterial.company_id == company_id, ProductMaterial.material_id == entity_id)
    elif kind == "pricing_rule":
        query = select(Product.id, Product.name).where(Product.company_id == company_id,
            Product.archived_at.is_(None), Product.pricing_rule_id == entity_id)
    elif kind == "production_stage":
        query = select(Product.id, Product.name).join(ProductProductionStage,
            ProductProductionStage.product_id == Product.id).where(Product.company_id == company_id,
            Product.archived_at.is_(None), ProductProductionStage.company_id == company_id,
            ProductProductionStage.production_stage_id == entity_id)
    else:
        raise ValueError(f"Unsupported dependency type: {kind}")
    return query.order_by(Product.name, Product.id)


def active_product_dependents(db, company_id, kind, entity_id):
    return list(db.execute(active_product_query(company_id, kind, entity_id)))


def active_product_summary(db, company_id, kind, entity_id):
    query = active_product_query(company_id, kind, entity_id)
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    return total, list(db.execute(query.limit(3)))


def impact_snapshot(db, company_id, kind, entity_id=None):
    if kind == "fees":
        rows = list(db.execute(select(Product.id, Product.name, Product.updated_at).where(
            Product.company_id == company_id, Product.archived_at.is_(None)).order_by(Product.name, Product.id)))
    else:
        query = active_product_query(company_id, kind, entity_id).subquery()
        rows = list(db.execute(select(Product.id, Product.name, Product.updated_at).join(
            query, query.c.id == Product.id).order_by(Product.name, Product.id)))
    stamp = "|".join(f"{row.id}:{row.updated_at.isoformat() if row.updated_at else ''}" for row in rows)
    revision = sha256(f"{kind}:{entity_id or ''}:{stamp}".encode()).hexdigest()
    return len(rows), rows[:3], revision


def require_impact_revision(db, company_id, kind, entity_id, expected_revision):
    total, rows, revision = impact_snapshot(db, company_id, kind, entity_id)
    if total and expected_revision is None:
        code = "impact_confirmation_required"
        message = "A confirmação do impacto é necessária. Volte ao formulário e consulte os produtos afetados antes de salvar."
    elif expected_revision is not None and revision != expected_revision:
        code = "impact_changed"
        message = "A lista de produtos afetados mudou desde a conferência. Volte ao formulário e consulte o impacto atualizado antes de salvar."
    else:
        return
    raise HTTPException(409, {
        "code": code,
        "message": message,
        "details": {
            "type": code,
            "entity_type": kind,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "total": total,
            "revision": revision,
            "items": [{"id": str(row.id), "name": row.name} for row in rows],
        },
    })


def archived_product_dependencies(db, company_id, product_id):
    missing = []
    material_rows = db.execute(select(Material.id, Material.name).join(
        ProductMaterial, ProductMaterial.material_id == Material.id).where(
            ProductMaterial.company_id == company_id, ProductMaterial.product_id == product_id,
            Material.company_id == company_id, Material.archived_at.is_not(None)))
    missing.extend({"type": "material", "type_name": "Material", "state": "Arquivado",
                    "id": str(row.id), "name": row.name} for row in material_rows)
    stage_rows = db.execute(select(ProductionStage.id, ProductionStage.name).join(
        ProductProductionStage, ProductProductionStage.production_stage_id == ProductionStage.id).where(
            ProductProductionStage.company_id == company_id, ProductProductionStage.product_id == product_id,
            ProductionStage.company_id == company_id, ProductionStage.archived_at.is_not(None)))
    missing.extend({"type": "production_stage", "type_name": "Etapa de produção", "state": "Arquivada",
                    "id": str(row.id), "name": row.name} for row in stage_rows)
    rule_rows = db.execute(select(PricingRule.id, PricingRule.name).join(
        Product, Product.pricing_rule_id == PricingRule.id).where(Product.company_id == company_id,
            Product.id == product_id, PricingRule.company_id == company_id, PricingRule.archived_at.is_not(None)))
    missing.extend({"type": "pricing_rule", "type_name": "Regra de preço", "state": "Arquivada",
                    "id": str(row.id), "name": row.name} for row in rule_rows)
    return sorted(missing, key=lambda item: (item["name"].casefold(), item["type"]))


def archived_product_dependency_page(db, company_id, product_id, page, page_size, search=None):
    rows = union_all(
        select(literal("material").label("type"), cast(Material.id, String).label("id"), Material.name.label("name"),
               literal("Material").label("type_name"), literal("Arquivado").label("state"))
        .join(ProductMaterial, ProductMaterial.material_id == Material.id)
        .where(ProductMaterial.company_id == company_id, ProductMaterial.product_id == product_id,
               Material.company_id == company_id, Material.archived_at.is_not(None)),
        select(literal("production_stage").label("type"), cast(ProductionStage.id, String).label("id"), ProductionStage.name.label("name"),
               literal("Etapa de produção").label("type_name"), literal("Arquivada").label("state"))
        .join(ProductProductionStage, ProductProductionStage.production_stage_id == ProductionStage.id)
        .where(ProductProductionStage.company_id == company_id, ProductProductionStage.product_id == product_id,
               ProductionStage.company_id == company_id, ProductionStage.archived_at.is_not(None)),
        select(literal("pricing_rule").label("type"), cast(PricingRule.id, String).label("id"), PricingRule.name.label("name"),
               literal("Regra de preço").label("type_name"), literal("Arquivada").label("state"))
        .join(Product, Product.pricing_rule_id == PricingRule.id)
        .where(Product.company_id == company_id, Product.id == product_id,
               PricingRule.company_id == company_id, PricingRule.archived_at.is_not(None)),
    ).subquery()
    query = select(rows)
    if search:
        query = query.where(rows.c.name.icontains(search, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    result = db.execute(query.order_by(rows.c.name, rows.c["type"], rows.c.id)
                        .offset((page - 1) * page_size).limit(page_size))
    return total, [dict(row._mapping) for row in result]


def dependency_conflict(kind, entity_id, name, total, rows):
    return {
        "message": f"Não é possível arquivar {name}: há produtos ativos vinculados.",
        "details": {
            "type": "active_product_dependencies", "entity_type": kind, "entity_id": str(entity_id),
            "total": total, "items": [
                {"id": str(row.id), "name": row.name, "href": f"/operacao/produtos/{row.id}"}
                for row in rows[:3]
            ],
        },
    }
