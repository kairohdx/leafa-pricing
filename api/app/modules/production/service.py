from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.dependencies import get_tenant_record, tenant_statement
from app.core.tenant_write import lock_company
from app.core.data_dependencies import impact_snapshot
from app.core.data_dependencies import active_product_summary, dependency_conflict
from app.db.pagination import paginate
from app.db.types import utc_now
from app.modules.audit.models import AuditEvent
from app.modules.production.models import ProductProductionStage, ProductionStage
from app.modules.production.schemas import ProductionStageRead
from app.modules.products.models import Product


def product(db, auth, product_id):
    return get_tenant_record(db, Product, product_id, auth)


def list_stages(db, auth, params, search=None, archived=False):
    statement = tenant_statement(ProductionStage, auth).where(
        ProductionStage.archived_at.is_not(None) if archived else ProductionStage.archived_at.is_(None))
    if search:
        statement = statement.where(ProductionStage.name.icontains(search, autoescape=True))
    return paginate(db, statement, params, ProductionStageRead, order_by=(ProductionStage.name.asc(), ProductionStage.id.asc()))


def product_stages(db, auth, product_id):
    product(db, auth, product_id)
    return list(db.scalars(tenant_statement(ProductProductionStage, auth).where(
        ProductProductionStage.product_id == product_id).options(selectinload(ProductProductionStage.stage))
        .order_by(ProductProductionStage.created_at, ProductProductionStage.id)))


def audit(db, auth, entity_type, entity_id, action, changes, request_id):
    db.add(AuditEvent(company_id=auth.company_id, actor_user_id=auth.user.id,
                      entity_type=entity_type, entity_id=entity_id, action=action,
                      changes=changes, request_id=request_id))


def create_stage(db, auth, data, request_id):
    lock_company(db, auth.company_id)
    record = ProductionStage(**data.model_dump(), company_id=auth.company_id)
    db.add(record)
    db.flush()
    audit(db, auth, "production_stage", record.id, "create", data.model_dump(mode="json"), request_id)
    db.commit()
    db.refresh(record)
    return record


def edit_stage(db, auth, stage_id, data, request_id):
    lock_company(db, auth.company_id)
    record = get_tenant_record(db, ProductionStage, stage_id, auth)
    values = data.model_dump(exclude_unset=True, exclude={"expected_impact_revision"})
    if "cost_per_unit" in values:
        total, _, revision = impact_snapshot(db, auth.company_id, "production_stage", record.id)
        if total and data.expected_impact_revision is None:
            raise HTTPException(409, "Confira os produtos afetados antes de salvar a alteração da etapa.")
        if data.expected_impact_revision is not None and revision != data.expected_impact_revision:
            raise HTTPException(409, "Os produtos relacionados mudaram desde a conferência. Confira o impacto atualizado antes de salvar.")
    changes = {}
    for field, value in values.items():
        before = getattr(record, field)
        if before != value:
            changes[field] = {"before": str(before) if isinstance(before, Decimal) else before,
                              "after": str(value) if isinstance(value, Decimal) else value}
            setattr(record, field, value)
    if changes:
        audit(db, auth, "production_stage", record.id, "update", changes, request_id)
        db.commit()
        db.refresh(record)
    return record


def delete_stage(db, auth, stage_id, request_id):
    lock_company(db, auth.company_id)
    record = get_tenant_record(db, ProductionStage, stage_id, auth)
    linked = db.scalar(select(ProductProductionStage.id).where(
        ProductProductionStage.company_id == auth.company_id,
        ProductProductionStage.production_stage_id == record.id).limit(1))
    if linked:
        raise HTTPException(409, "Production stage is linked to one or more products.")
    audit(db, auth, "production_stage", record.id, "delete", {
        "name": record.name, "cost_per_unit": str(record.cost_per_unit)}, request_id)
    db.delete(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Production stage is linked to one or more products.") from None


def link_stage(db, auth, product_id, stage_id, quantity, request_id):
    lock_company(db, auth.company_id)
    record_product = product(db, auth, product_id)
    stage = get_tenant_record(db, ProductionStage, stage_id, auth)
    if stage.archived_at is not None:
        raise HTTPException(409, "Restaure a etapa antes de vinculá-la a um produto.")
    link = ProductProductionStage(company_id=auth.company_id, product_id=record_product.id,
                                  production_stage_id=stage.id, quantity=quantity)
    db.add(link)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Production stage is already linked to this product.") from None
    record_product.updated_at = utc_now()
    audit(db, auth, "product", record_product.id, "production_stage_link", {
        "link_id": str(link.id), "production_stage_id": str(stage.id), "name": stage.name,
        "cost_per_unit": str(stage.cost_per_unit), "quantity": str(quantity)}, request_id)
    db.commit()
    db.refresh(link)
    return db.scalar(select(ProductProductionStage).where(ProductProductionStage.id == link.id)
                     .options(selectinload(ProductProductionStage.stage)))


def unlink_stage(db, auth, product_id, link_id, request_id):
    lock_company(db, auth.company_id)
    record_product = product(db, auth, product_id)
    link = db.scalar(tenant_statement(ProductProductionStage, auth).where(
        ProductProductionStage.id == link_id,
        ProductProductionStage.product_id == record_product.id).options(selectinload(ProductProductionStage.stage)))
    if link is None:
        raise HTTPException(404, "Production stage link not found.")
    audit(db, auth, "product", record_product.id, "production_stage_unlink", {
        "link_id": str(link.id), "production_stage_id": str(link.production_stage_id),
        "name": link.stage.name, "cost_per_unit": str(link.stage.cost_per_unit)}, request_id)
    db.delete(link)
    record_product.updated_at = utc_now()
    db.commit()


def archive_stage(db, auth, stage_id, archived, request_id):
    lock_company(db, auth.company_id)
    record = get_tenant_record(db, ProductionStage, stage_id, auth)
    if (record.archived_at is not None) == archived:
        return record
    if archived:
        total, dependents = active_product_summary(db, auth.company_id, "production_stage", record.id)
        if total:
            raise HTTPException(409, dependency_conflict("production_stage", record.id, record.name, total, dependents))
    record.archived_at = utc_now() if archived else None
    audit(db, auth, "production_stage", record.id, "archive" if archived else "restore",
          {"archived": archived}, request_id)
    db.commit()
    db.refresh(record)
    return record
