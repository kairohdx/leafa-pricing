from decimal import Decimal as D
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.db import models
from app.db.base import Base
from app.db.session import build_engine
from app.modules.pricing.domain import (
    ConditionalExpense as DomainConditionalExpense,
    FeeBand,
    FeeProfile,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.domain import (
    MaximumDiscountAvailable,
    MinimumPriceAvailable,
)
from app.modules.pricing.groups import list_groups, members
from app.modules.pricing.groups_router import GroupQuery
from app.modules.pricing.simulation_schemas import ConditionalExpense
from app.modules.units.service import seed_catalog
from app.pagination import PaginationParams
from tests.test_companies import client
from tests.test_materials import catalog, material


def grouping_fixture(db):
    company = models.Company(name="Loja", slug=str(uuid4()))
    other = models.Company(name="Outra", slug=str(uuid4()))
    db.add_all([company, other])
    db.flush()
    seed_catalog(db)
    mass = db.query(models.UnitDimension).filter_by(code="mass").one()
    raw = 9_223_372_036_854_775_807
    a = models.UnitOfMeasure(code="ratio-a", name="A", symbol="A", dimension_id=mass.id,
                             factor_numerator=raw, factor_denominator=3)
    b = models.UnitOfMeasure(code="ratio-b", name="B", symbol="B", dimension_id=mass.id,
                             factor_numerator=raw, factor_denominator=6)
    db.add_all([a, b])
    db.flush()
    rules = [models.PricingRule(company_id=company.id, name=f"Regra {i}",
              strategy_key="fixed_addition", parameters={"addition": "5"}) for i in range(2)]
    materials = [models.Material(company_id=company.id, name=f"Material {i}", purchase_unit_code="kg",
                 purchase_cost=D("70"), purchase_quantity=D("1")) for i in range(2)]
    stages = [models.ProductionStage(company_id=company.id, name=f"Produção {i}", cost_per_unit=D("1"))
              for i in range(2)]
    db.add_all(rules + materials + stages)
    db.flush()

    def product(key, name, *, tenant=company, rule=None, sku=None):
        value = models.Product(id=UUID(int=key), company_id=tenant.id, name=name, sku=sku,
                               pricing_rule_id=rule.id if rule else None)
        db.add(value)
        return value

    def compose(value, material, qty, unit):
        db.add(models.ProductMaterial(company_id=company.id, product_id=value.id, material_id=material.id,
                                      quantity=D(qty), unit_code=unit))

    def produce(value, stage, qty):
        db.add(models.ProductProductionStage(company_id=company.id, product_id=value.id,
                 production_stage_id=stage.id, quantity=D(qty)))

    first = product(1, "Alfa", rule=rules[0])
    second = product(2, "Beta", rule=rules[0], sku="b%_2")
    third = product(3, "Delta", rule=rules[1])
    fourth = product(4, "Gama", rule=rules[0])
    fifth = product(5, "Epsilon", rule=rules[0])
    sixth = product(6, "Tecido A")
    seventh = product(7, "Tecido B")
    eighth = product(8, "Tecido C")
    ninth = product(9, "Vazio")
    product(10, "Outra Loja", tenant=other)
    db.flush()
    for value, qty, unit in [(first, "1", "kg"), (second, "1000", "g"),
                              (third, "1", "kg"), (fourth, "1000.000001", "g")]:
        if value is second:
            produce(value, stages[1], "1")
            produce(value, stages[0], "1")
        else:
            produce(value, stages[0], "1")
            produce(value, stages[1], "1")
        compose(value, materials[0], qty, unit)
    # Same numerical cost and rule as Alfa, with a different material and production quantity.
    compose(fifth, materials[1], "1", "kg")
    produce(fifth, stages[0], "2")
    # Products whose normalized numerators require more than signed 64 bits.
    compose(sixth, materials[0], "4000000000000", a.code)
    compose(seventh, materials[0], "8000000000000", b.code)
    compose(eighth, materials[0], "8000000000000.000001", b.code)
    db.flush()
    return company, other, first, second, ninth, stages


def assert_grouping(db):
    company, other, first, second, empty, stages = grouping_fixture(db)
    auth = SimpleNamespace(company_id=company.id)
    result = list_groups(db, auth, GroupQuery(page_size=1))
    assert result["total"] == 7 and result["total_products"] == 9
    group, = result["items"]
    assert group["product_id"] == first.id
    assert group["product_count"] == 2 and group["reference_price"] == "77.00"
    assert group["estimated_gain"] is None and group["reason"].startswith("Configure as taxas")
    searched = list_groups(db, auth, GroupQuery(search="%_2"))
    assert searched["total"] == 1 and searched["total_products"] == 2
    assert searched["items"][0]["group_id"] == group["group_id"]
    page = members(db, auth, group["group_id"], PaginationParams(page=2, page_size=1))
    assert page["total"] == 2 and page["items"][0]["id"] == second.id
    assert members(db, auth, group["group_id"], PaginationParams(page=3, page_size=1))["items"] == []
    assert list_groups(db, auth, GroupQuery(search="Tecido"))["total"] == 2
    assert list_groups(db, auth, GroupQuery(search=empty.name))["items"][0]["total_cost"] is None
    with pytest.raises(HTTPException) as cross:
        members(db, SimpleNamespace(company_id=other.id), group["group_id"], PaginationParams())
    assert cross.value.status_code == 404

    profile = models.MarketplaceFeeProfile(company_id=company.id)
    profile.bands.append(models.MarketplaceFeeBand(company_id=company.id, minimum_price=D("0"),
                                                  commission_percent=D("10"), fixed_fee=D("1")))
    db.add(profile)
    db.flush()
    result = list_groups(db, auth, GroupQuery(search="Beta", discount=D("0"),
                         expenses=[ConditionalExpense(name="Live", fixed_amount=D("2"))]))
    assert result["items"][0]["estimated_gain"] == "-5.70"
    stages[0].cost_per_unit = D("2")
    db.flush()
    result = list_groups(db, auth, GroupQuery(search="Beta"))
    assert result["items"][0]["total_cost"] == "73.00"
    assert result["items"][0]["group_id"] == group["group_id"]

    first.pricing_rule.version += 1
    db.flush()
    with pytest.raises(HTTPException) as stale:
        members(db, auth, group["group_id"], PaginationParams())
    assert stale.value.status_code == 404


def test_exact_grouping_on_sqlite():
    engine = build_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            assert_grouping(db)
    finally:
        engine.dispose()


def test_rounding_dips_rounding_policy_and_conditional_fees_in_inverse_search():
    # Two 25% charges each jump by one cent simultaneously at R$ 0.02.
    band = FeeBand(D("0"), None, D("25"), D("0"))
    profile = FeeProfile((band,), mandatory_percent=D("25"))
    result = PricingEngine.minimum_announced_price(D("0"), D("0"), "fixed", D("0.01"), profile)
    assert isinstance(result, MinimumPriceAvailable)
    assert result.announced_price == D("0.01")
    assert PricingEngine.simulate(
        D("0"), "0.02", "0", profile
    ).settlement.estimated_gain == D("0.00")
    capped = [DomainConditionalExpense("Live", D("10"), D("1"), D("0.50"))]
    result = PricingEngine.minimum_announced_price(
        D("4"), D("25"), "fixed", D("0.50"), profile, rounding="ending_99",
        conditional_expenses=capped)
    assert isinstance(result, MinimumPriceAvailable)
    assert result.announced_price.as_tuple().exponent == -2
    assert result.announced_price % 1 == D("0.99")
    assert result.promotion.settlement.gain_after_all_conditional_expenses >= D("0.50")
    before = result.announced_price - 1
    previous = PricingEngine.simulate(D("4"), before, "25", profile, capped)
    assert previous.settlement.gain_after_all_conditional_expenses < D("0.50")
    exact = PricingEngine.maximum_discount(D("0.02"), D("0"), "fixed", D("0.01"), profile)
    assert isinstance(exact, MaximumDiscountAvailable)
    assert exact.maximum_discount_percent == D("75.000000")


def test_group_api_fees_simulations_and_stale_selection(catalog):
    client, admin, other = catalog
    mat = material(client, admin, purchase_cost="70").json()
    rule = client.post("/pricing-rules", headers=admin, json={
        "name": "Margem com taxas", "strategy_key": "margin_fees",
        "parameters": {"margin": "20", "fees": "10", "fixed_cost": "4", "rounding": "ending_99"},
    }).json()
    item = client.post("/products", headers=admin, json={
        "name": "Loja A", "pricing_rule_id": rule["id"],
    }).json()
    component = client.post(f"/products/{item['id']}/materials", headers=admin, json={
        "material_id": mat["id"], "quantity": "125", "unit_code": "g",
    }).json()
    profile = client.post("/marketplace-fee-profiles", headers=admin, json={"bands": [{
        "minimum_price": "0", "maximum_price": None, "commission_percent": "10", "fixed_fee": "4",
    }]})
    assert profile.status_code == 201
    path = "/operational/pricing/groups"
    assert client.post(path, json={}).status_code == 401
    body = {"discount": "0", "expenses": [{"name": "Live", "fixed_amount": "1"}]}
    page = client.post(path, headers=admin, json=body)
    assert page.status_code == 200, page.text
    group, = page.json()["items"]
    assert group["total_cost"] == "8.75"
    assert group["reference_price"] == "18.99"
    assert group["estimated_gain"] == "3.34"
    selected = f"{path}/{group['group_id']}"
    preview = {
        "products": [{"product_id": group["product_id"]}], "discounts": ["0", "25", "60", "90"],
        "applied_expenses": body["expenses"], "use_rule_target": True,
        "conditional_scenarios": [{"name": "Afiliado", "expenses": [{"name": "Afiliado", "percent": "10"}]}],
    }
    assert client.get(f"{selected}/members", headers=other).status_code == 404
    result = client.post(f"{selected}/preview", headers=admin, json=preview)
    assert result.status_code == 200, result.text
    result = result.json()["items"][0]
    assert result["target_gain"] == "3.80"
    zero, promotion, _, extreme = result["scenarios"]
    assert zero["estimated_gain"] == "4.34"
    assert zero["gain_after_all_conditional_expenses"] == "3.34"
    assert zero["total_fees_with_conditional_expenses"] == "6.90"
    assert zero["meets_target"] is False
    assert zero["conditional_scenarios"][0]["gain_after_all_conditional_expenses"] == "2.44"
    assert promotion["discount_percent"] == "25" and extreme["discount_percent"] == "90"
    edited = client.patch(f"/products/{item['id']}/materials/{component['id']}", headers=admin,
                          json={"quantity": "126"})
    assert edited.status_code == 200
    assert client.post(f"{selected}/preview", headers=admin, json=preview).status_code == 404
