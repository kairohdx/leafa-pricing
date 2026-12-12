from typing import Annotated
from uuid import UUID
from pydantic import Field, AwareDatetime
from app.schemas import Schema, Patch, TenantRead, Quantity, Name, Code
from app.modules.production.schemas import ProductProductionStageRead

class ProductMaterialCreate(Schema):
    material_id: UUID
    quantity: Quantity
    unit_code: Code

class ProductMaterialUpdate(Patch):
    quantity: Quantity | None = None
    unit_code: Code | None = None

class ProductMaterialRead(ProductMaterialCreate, TenantRead):
    pass
    product_id: UUID



class ProductCreate(Schema):
    name: Name
    sku: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    description: str | None = None
    pricing_rule_id: UUID | None = None

class ProductUpdate(Patch):
    name: Name | None = None
    sku: Annotated[str, Field(min_length=1, max_length=60)] | None = Field(default=None, json_schema_extra={"nullable": True})
    description: str | None = Field(default=None, json_schema_extra={"nullable": True})
    pricing_rule_id: UUID | None = Field(default=None, json_schema_extra={"nullable": True})

class ProductSummary(ProductCreate, TenantRead):
    archived_at: AwareDatetime | None = None


class ProductRead(ProductSummary):
    materials: list[ProductMaterialRead] = Field(default_factory=list)
    production_stages: list[ProductProductionStageRead] = Field(default_factory=list)
