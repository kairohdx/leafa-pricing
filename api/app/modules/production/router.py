from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.dependencies import AdminAuth, CurrentAuth, Database
from app.core.dependencies import get_tenant_record
from app.modules.production import service
from app.modules.production.schemas import (
    ProductProductionStageCreate, ProductProductionStageRead,
    ProductionStageCreate, ProductionStageRead, ProductionStageUpdate,
)
from app.modules.production.models import ProductionStage
from app.pagination import Page, PaginationParams


router = APIRouter(tags=["Production"])
Pagination = Annotated[PaginationParams, Depends()]


@router.get("/production-stages", response_model=Page[ProductionStageRead])
def list_stages(db: Database, auth: CurrentAuth, params: Pagination,
                search: Annotated[str | None, Query(max_length=180)] = None, archived: bool = False):
    return service.list_stages(db, auth, params, search, archived)


@router.post("/production-stages", response_model=ProductionStageRead, status_code=201)
def create_stage(data: ProductionStageCreate, request: Request, db: Database, auth: AdminAuth):
    return service.create_stage(db, auth, data, request.state.request_id)


@router.get("/production-stages/{stage_id}", response_model=ProductionStageRead)
def read_stage(stage_id: UUID, db: Database, auth: CurrentAuth):
    return get_tenant_record(db, ProductionStage, stage_id, auth)


@router.patch("/production-stages/{stage_id}", response_model=ProductionStageRead)
def edit_stage(stage_id: UUID, data: ProductionStageUpdate, request: Request,
               db: Database, auth: AdminAuth):
    return service.edit_stage(db, auth, stage_id, data, request.state.request_id)


@router.delete("/production-stages/{stage_id}", status_code=204)
def delete_stage(stage_id: UUID, request: Request, db: Database, auth: AdminAuth):
    service.delete_stage(db, auth, stage_id, request.state.request_id)
    return Response(status_code=204)


@router.post("/production-stages/{stage_id}/archive", response_model=ProductionStageRead)
def archive_stage(stage_id: UUID, request: Request, db: Database, auth: AdminAuth):
    return service.archive_stage(db, auth, stage_id, True, request.state.request_id)


@router.post("/production-stages/{stage_id}/restore", response_model=ProductionStageRead)
def restore_stage(stage_id: UUID, request: Request, db: Database, auth: AdminAuth):
    return service.archive_stage(db, auth, stage_id, False, request.state.request_id)


@router.get("/products/{product_id}/production-stages", response_model=list[ProductProductionStageRead])
def list_product_stages(product_id: UUID, db: Database, auth: CurrentAuth):
    return service.product_stages(db, auth, product_id)


@router.post("/products/{product_id}/production-stages", response_model=ProductProductionStageRead, status_code=201)
def link_stage(product_id: UUID, data: ProductProductionStageCreate, request: Request,
               db: Database, auth: AdminAuth):
    return service.link_stage(db, auth, product_id, data.production_stage_id, data.quantity, request.state.request_id)


@router.delete("/products/{product_id}/production-stages/{link_id}", status_code=204)
def unlink_stage(product_id: UUID, link_id: UUID, request: Request,
                 db: Database, auth: AdminAuth):
    service.unlink_stage(db, auth, product_id, link_id, request.state.request_id)
    return Response(status_code=204)
