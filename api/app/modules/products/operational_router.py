from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.dependencies import AdminAuth, CurrentAuth, Database
from app.modules.products import operational_service as service
from app.modules.products.operational_schemas import (
    MaterialCostInput, MaterialUnitCost, OperationalMaterialSummary, OperationalProductCosts,
    OperationalProductDetail, OperationalProductPreview, OperationalProductSummary, OperationalProductWrite,
    OperationalStageSummary,
)
from app.modules.products.schemas import ProductRead
from app.pagination import Page, PaginationParams


router = APIRouter(prefix="/operational", tags=["Operational catalog"])
Pagination = Annotated[PaginationParams, Depends()]
Search = Annotated[str | None, Query(max_length=180)]


@router.get("/products", response_model=Page[OperationalProductSummary])
def products(db: Database, auth: CurrentAuth, params: Pagination, search: Search = None, archived: bool = False):
    return service.list_products(db, auth, params, search, archived)


@router.get("/products/sku-availability")
def sku_availability(sku: Annotated[str, Query(min_length=1, max_length=60)], db: Database, auth: AdminAuth,
                     exclude_product_id: UUID | None = None):
    return {"available": service.sku_available(db, auth, sku.strip(), exclude_product_id)}


@router.post("/products", response_model=ProductRead, status_code=201)
def create_product(data: OperationalProductWrite, request: Request, db: Database, auth: AdminAuth):
    return service.write_product(db, auth, data, request.state.request_id)


@router.get("/products/{product_id}", response_model=OperationalProductDetail)
def read_product(product_id: UUID, db: Database, auth: CurrentAuth):
    return service.product_detail(db, auth, product_id)


@router.put("/products/{product_id}", response_model=ProductRead)
def update_product(product_id: UUID, data: OperationalProductWrite, request: Request, db: Database, auth: AdminAuth):
    return service.write_product(db, auth, data, request.state.request_id, product_id)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(product_id: UUID, request: Request, db: Database, auth: AdminAuth):
    service.delete_product(db, auth, product_id, request.state.request_id)
    return Response(status_code=204)


@router.post("/products/preview", response_model=OperationalProductCosts)
def preview_product(data: OperationalProductPreview, db: Database, auth: CurrentAuth):
    return service.preview_product(db, auth, data)


@router.get("/materials", response_model=Page[OperationalMaterialSummary])
def materials(db: Database, auth: CurrentAuth, params: Pagination, search: Search = None, archived: bool = False):
    return service.list_materials(db, auth, params, search, archived)


@router.post("/materials/preview", response_model=MaterialUnitCost)
def preview_material(data: MaterialCostInput, db: Database, auth: CurrentAuth):
    return service.preview_material(db, data)


@router.get("/production-stages", response_model=Page[OperationalStageSummary])
def production_stages(db: Database, auth: CurrentAuth, params: Pagination, search: Search = None, archived: bool = False):
    return service.list_stages(db, auth, params, search, archived)
