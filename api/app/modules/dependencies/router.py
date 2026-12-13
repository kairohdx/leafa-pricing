from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from app.core.data_dependencies import active_product_query, archived_product_dependency_page, impact_snapshot
from app.modules.products.models import Product
from app.core.dependencies import CurrentAuth, Database, get_tenant_record
from app.modules.materials.models import Material
from app.modules.pricing.models import PricingRule
from app.modules.production.models import ProductionStage
from app.pagination import PaginationParams

router = APIRouter(prefix="/dependencies", tags=["Dependencies"])
Pagination = Annotated[PaginationParams, Depends()]


@router.get("/impact/fees")
def fee_impact(db: Database, auth: CurrentAuth):
    total, rows, revision = impact_snapshot(db, auth.company_id, "fees")
    return {"entity_type": "fees", "total": total, "items": [{"id": str(row.id), "name": row.name} for row in rows], "revision": revision}


@router.get("/impact/{kind}/{entity_id}")
def dependency_impact(kind: str, entity_id: UUID, db: Database, auth: CurrentAuth):
    models = {"material": Material, "pricing_rule": PricingRule, "production_stage": ProductionStage}
    model = models.get(kind)
    if model is None:
        raise HTTPException(404, "Record not found.")
    entity = get_tenant_record(db, model, entity_id, auth)
    total, rows, revision = impact_snapshot(db, auth.company_id, kind, entity.id)
    return {"entity_type": kind, "entity_id": str(entity.id), "entity_name": entity.name, "total": total,
            "items": [{"id": str(row.id), "name": row.name} for row in rows], "revision": revision}


@router.get("/{kind}/{entity_id}")
def list_dependents(kind: str, entity_id: UUID, db: Database, auth: CurrentAuth, params: Pagination,
                    search: Annotated[str | None, Query(max_length=180)] = None):
    if kind == "archived_product":
        product = get_tenant_record(db, Product, entity_id, auth)
        total, items = archived_product_dependency_page(db, auth.company_id, product.id,
            params.page, params.page_size, search)
        total_pages = (total + params.page_size - 1) // params.page_size
        for item in items:
            if item["type"] == "production_stage":
                item["href"] = "/operacao/insumos?tab=production&archived=true"
            elif item["type"] == "material":
                item["href"] = "/operacao/insumos?tab=material&archived=true"
            else:
                item["href"] = "/operacao/configuracoes?aba=regras"
        return {"entity_type": kind, "entity_id": str(product.id), "entity_name": product.name,
                "total": total, "page": params.page, "page_size": params.page_size,
                "total_pages": total_pages, "has_next": params.page < total_pages,
                "has_previous": params.page > 1 and total > 0, "items": items}
    models = {"material": Material, "pricing_rule": PricingRule, "production_stage": ProductionStage}
    model = models.get(kind)
    if model is None:
        raise HTTPException(404, "Record not found.")
    entity = get_tenant_record(db, model, entity_id, auth)
    query = active_product_query(auth.company_id, kind, entity.id)
    if search:
        query = query.where(Product.name.icontains(search, autoescape=True)
                            | Product.sku.icontains(search, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = db.execute(query.offset(params.offset).limit(params.page_size))
    items = [{"id": str(row.id), "name": row.name, "href": f"/operacao/produtos/{row.id}"} for row in rows]
    total_pages = (total + params.page_size - 1) // params.page_size
    return {"entity_type": kind, "entity_id": str(entity.id), "entity_name": entity.name,
            "total": total, "page": params.page, "page_size": params.page_size,
            "total_pages": total_pages, "has_next": params.page < total_pages,
            "has_previous": params.page > 1 and total > 0, "items": items}
