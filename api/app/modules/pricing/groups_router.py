from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from app.core.dependencies import CurrentAuth, Database
from app.modules.pricing import catalog_simulation, groups
from app.modules.pricing.fee_schemas import Percent
from app.modules.pricing.simulation_schemas import CatalogSimulationRequest, CatalogSimulationResult, ConditionalExpense
from app.pagination import Page, PaginationParams
from app.schemas import Schema

router = APIRouter(prefix="/operational/pricing/groups", tags=["Operational pricing"])
Pagination = Annotated[PaginationParams, Depends()]


class GroupQuery(PaginationParams):
    search: str = Field(default="", max_length=180)
    discount: Percent = Decimal("25")
    expenses: list[ConditionalExpense] = Field(default_factory=list, max_length=10)


class GroupMember(Schema):
    id: UUID
    name: str
    sku: str | None
    pricing_rule_id: UUID | None


class PricingGroup(Schema):
    group_id: str
    product_id: UUID
    product_name: str
    sku: str | None
    pricing_rule_id: UUID | None
    product_count: int
    total_cost: str | None
    reference_price: str | None
    estimated_gain: str | None
    reason: str | None


class GroupPage(Page[PricingGroup]):
    total_products: int
    marketplace_profile_id: UUID | None
    discount: Percent


@router.post("", response_model=GroupPage)
def list_groups(query: GroupQuery, db: Database, auth: CurrentAuth):
    return groups.list_groups(db, auth, query)


@router.get("/{group_id}/members", response_model=Page[GroupMember])
def members(group_id: str, params: Pagination, db: Database, auth: CurrentAuth):
    return groups.members(db, auth, group_id, params)


@router.post("/{group_id}/preview", response_model=CatalogSimulationResult)
def preview(group_id: str, data: CatalogSimulationRequest, db: Database, auth: CurrentAuth):
    groups.members(db, auth, group_id, PaginationParams(page_size=1))
    if len(data.products) != 1 or data.products[0].product_id.hex != group_id.split(".", 1)[0]:
        raise HTTPException(422, "Informe o produto representante do agrupamento.")
    return catalog_simulation.simulate_batch(db, auth, data)
