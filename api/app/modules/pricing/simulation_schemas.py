from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field, model_validator

from app.modules.pricing.fee_schemas import Percent
from app.modules.pricing.schemas import Parameters
from app.schemas import Money, Name, Schema, exact


GainValue = Annotated[Decimal, BeforeValidator(exact), Field(ge=0, le=Decimal("1000000000000"), decimal_places=6, allow_inf_nan=False)]


class SimulationProductInput(Schema):
    product_id: UUID
    announced_price: Money | None = None


class TargetGain(Schema):
    kind: Literal["fixed", "markup_percent"]
    value: GainValue


class PricingOverride(Schema):
    strategy_key: str = Field(min_length=1, max_length=60)
    parameters: Parameters


class ConditionalExpense(Schema):
    name: Name
    percent: Percent = Decimal("0")
    fixed_amount: Money = Decimal("0")
    percent_cap: Money | None = None


class ConditionalScenario(Schema):
    name: Name
    expenses: list[ConditionalExpense] = Field(min_length=1, max_length=10)


class CatalogSimulationRequest(Schema):
    products: list[SimulationProductInput] = Field(min_length=1, max_length=100)
    discounts: list[Percent] = Field(min_length=1, max_length=50)
    promotion_discount_percent: Percent = Decimal("0")
    target_gain: TargetGain | None = None
    pricing_override: PricingOverride | None = None
    conditional_scenarios: list[ConditionalScenario] = Field(default_factory=list, max_length=12)
    applied_expenses: list[ConditionalExpense] = Field(default_factory=list, max_length=10)
    use_rule_target: bool = False
    calculate_limits: bool = True

    @model_validator(mode="after")
    def unique_products_and_discounts(self):
        ids = [row.product_id for row in self.products]
        if len(ids) != len(set(ids)):
            raise ValueError("Cada produto deve aparecer somente uma vez.")
        if len(self.discounts) != len(set(self.discounts)):
            raise ValueError("Os descontos não podem se repetir.")
        return self


class SimulationCosts(Schema):
    material_cost: str
    production_cost: str
    total_cost: str | None
    components: list[dict]
    production_stages: list[dict]
    issues: list[str]


class CatalogSimulationProduct(Schema):
    product_id: UUID
    product_name: str | None
    status: Literal["available", "unavailable"]
    reason: str | None
    costs: SimulationCosts | None
    pricing_rule_id: UUID | None
    reference_price: str | None
    override_price: str | None = None
    announced_price_used: str | None
    scenarios: list[dict] = Field(default_factory=list)
    recommendation: dict | None = None
    discount_limits: dict | None = None
    target_gain: str | None = None


class CatalogSimulationResult(Schema):
    marketplace_profile_id: UUID | None
    marketplace_key: Literal["tiktok_shop"]
    items: list[CatalogSimulationProduct]


class CatalogSummaryItem(Schema):
    product_id: UUID
    product_name: str
    sku: str | None
    status: Literal["available", "unavailable"]
    reason: str | None
    material_cost: str
    production_cost: str
    total_cost: str | None
    reference_price: str | None
    standard_gain: str | None
    reference_discount_percent: str
    reference_discount_gain: str | None


class CatalogSummaryPage(Schema):
    items: list[CatalogSummaryItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    has_next: bool
    has_previous: bool
