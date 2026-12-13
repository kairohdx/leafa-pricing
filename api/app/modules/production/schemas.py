from typing import Annotated
from uuid import UUID
from datetime import datetime

from pydantic import Field

from app.schemas import Money, Name, Patch, Quantity, Schema, TenantRead


class ProductionStageCreate(Schema):
    name: Name
    cost_per_unit: Money
    description: str | None = None


class ProductionStageUpdate(Patch):
    expected_impact_revision: Annotated[str, Field(min_length=64, max_length=64)] | None = None
    name: Name | None = None
    cost_per_unit: Money | None = None
    description: str | None = Field(default=None, json_schema_extra={"nullable": True})


class ProductionStageRead(ProductionStageCreate, TenantRead):
    archived_at: datetime | None


class ProductProductionStageRead(Schema):
    id: UUID
    product_id: UUID
    production_stage_id: UUID
    quantity: Quantity
    stage: ProductionStageRead


class ProductProductionStageCreate(Schema):
    production_stage_id: UUID
    quantity: Quantity = 1
