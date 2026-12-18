from decimal import Decimal
from uuid import UUID

from app.modules.materials.schemas import MaterialRead
from app.modules.pricing.fee_schemas import Percent
from app.modules.pricing.schemas import PricingRuleRead
from app.modules.production.schemas import ProductionStageRead, ProductProductionStageCreate
from app.modules.products.schemas import ProductCreate, ProductMaterialCreate, ProductRead, ProductSummary
from app.schemas import Code, Money, Quantity, Schema


class OperationalProductWrite(ProductCreate):
    materials: list[ProductMaterialCreate]
    production_stages: list[ProductProductionStageCreate]


class OperationalProductPreview(OperationalProductWrite):
    product_id: UUID | None = None
    discount: Percent = Decimal(0)


class MaterialCostRow(Schema):
    material_id: UUID
    cost: str


class ProductionCostRow(Schema):
    production_stage_id: UUID
    cost: str


class OperationalProductCosts(Schema):
    material_cost: str
    production_cost: str
    total_cost: str | None
    reference_price: str | None
    effective_price: str | None
    estimated_gain: str | None
    reason: str | None
    materials: list[MaterialCostRow]
    production_stages: list[ProductionCostRow]
    pricing: dict | None = None
    settlement: dict | None = None


class OperationalProductSummary(ProductSummary):
    total_cost: str | None
    reference_price: str | None
    can_delete: bool


class OperationalProductDetail(ProductRead):
    material_records: list[MaterialRead]
    pricing_rule: PricingRuleRead | None


class OperationalMaterialSummary(MaterialRead):
    product_count: int
    unit_cost: str


class OperationalStageSummary(ProductionStageRead):
    product_count: int


class MaterialCostInput(Schema):
    purchase_unit_code: Code
    purchase_quantity: Quantity
    purchase_cost: Money


class MaterialUnitCost(Schema):
    unit_cost: str
