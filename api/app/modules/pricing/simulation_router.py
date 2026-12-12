from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import CurrentAuth, Database
from app.modules.pricing import catalog_simulation
from app.modules.pricing.fee_schemas import Percent
from app.modules.pricing.simulation_schemas import CatalogSimulationRequest, CatalogSimulationResult, CatalogSummaryPage
from app.pagination import PaginationParams


router = APIRouter(prefix="/catalog-simulation", tags=["Catalog simulation"])
Pagination = Annotated[PaginationParams, Depends()]


@router.get("", response_model=CatalogSummaryPage)
def summary(db: Database, auth: CurrentAuth, params: Pagination,
            reference_discount: Annotated[Percent, Query()] = Decimal("25"),
            search: Annotated[str | None, Query(max_length=180)] = None):
    return catalog_simulation.catalog_summary(db, auth, params, reference_discount, search)


@router.post("/preview", response_model=CatalogSimulationResult)
def preview(data: CatalogSimulationRequest, db: Database, auth: CurrentAuth):
    return catalog_simulation.simulate_batch(db, auth, data)
