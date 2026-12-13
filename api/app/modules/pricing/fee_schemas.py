from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BeforeValidator, Field

from app.schemas import Money, Name, Patch, Schema, TenantRead, exact


Percent = Annotated[Decimal, BeforeValidator(exact), Field(ge=0, le=100, decimal_places=6, allow_inf_nan=False)]


class ConfiguredExpense(Schema):
    name: Name
    percent: Percent = Decimal(0)
    fixed_amount: Money = Decimal(0)
    percent_cap: Money | None = None


def unique_expense_names(expenses):
    names = {item.name.casefold() for item in expenses}
    if len(names) != len(expenses):
        raise ValueError("Use nomes diferentes para cada despesa adicional.")
    return expenses


ConditionalExpenses = Annotated[list[ConfiguredExpense], Field(max_length=10), AfterValidator(unique_expense_names)]


class FeeBandInput(Schema):
    minimum_price: Money
    maximum_price: Money | None = None
    commission_percent: Percent
    fixed_fee: Money


class MarketplaceFeeProfileCreate(Schema):
    marketplace_key: Literal["tiktok_shop"] = "tiktok_shop"
    mandatory_percent: Percent = Decimal("0")
    mandatory_fixed_fee: Money = Decimal("0")
    mandatory_percent_cap: Money | None = None
    bands: list[FeeBandInput] = Field(min_length=1, max_length=50)
    conditional_expenses: ConditionalExpenses = Field(default_factory=list)


class MarketplaceFeeProfileUpdate(Patch):
    expected_impact_revision: Annotated[str, Field(min_length=64, max_length=64)] | None = None
    mandatory_percent: Percent | None = None
    mandatory_fixed_fee: Money | None = None
    mandatory_percent_cap: Money | None = Field(default=None, json_schema_extra={"nullable": True})
    bands: list[FeeBandInput] | None = Field(default=None, min_length=1, max_length=50)
    conditional_expenses: ConditionalExpenses | None = None


class FeeBandRead(FeeBandInput, TenantRead):
    profile_id: UUID


class MarketplaceFeeProfileRead(Schema):
    id: UUID
    company_id: UUID
    marketplace_key: Literal["tiktok_shop"]
    mandatory_percent: Percent
    mandatory_fixed_fee: Money
    mandatory_percent_cap: Money | None
    bands: list[FeeBandRead]
    conditional_expenses: ConditionalExpenses

