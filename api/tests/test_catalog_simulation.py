from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from uuid import UUID
from sqlalchemy import event

from app.modules.pricing.models import PricingRule
from app.modules.sales.models import Sale
from tests.test_companies import client
from tests.test_materials import catalog


def setup_simulation(client, admin):
    product = client.post("/products", headers=admin, json={"name": "Camisa", "sku": "CAM-01"}).json()
    stage = client.post("/production-stages", headers=admin,
        json={"name": "Costura", "cost_per_unit": "13.00"}).json()
    assert client.post(f"/products/{product['id']}/production-stages", headers=admin,
        json={"production_stage_id": stage["id"], "quantity": "1"}).status_code == 201
    rule = client.post("/pricing-rules", headers=admin, json={"name": "Markup 25", "strategy_key": "markup_percent",
        "parameters": {"percentage": "25"}}).json()
    assert client.patch(f"/products/{product['id']}", headers=admin,
                        json={"pricing_rule_id": rule["id"]}).status_code == 200
    fee = client.post("/marketplace-fee-profiles", headers=admin, json={"bands": [
        {"minimum_price": "0.00", "maximum_price": "50.00", "commission_percent": "10", "fixed_fee": "4.00"},
        {"minimum_price": "50.00", "maximum_price": None, "commission_percent": "6", "fixed_fee": "6.00"},
    ]})
    assert fee.status_code == 201, fee.text
    return product, rule, fee.json()


def test_catalog_simulation_cost_reference_discount_recommendation_and_ephemeral_inputs(catalog):
    client, admin, _ = catalog
    product, rule, _ = setup_simulation(client, admin)
    body = {"products": [{"product_id": product["id"]}], "discounts": ["0", "25"],
        "promotion_discount_percent": "25", "target_gain": {"kind": "fixed", "value": "4.00"},
        "conditional_scenarios": [{"name": "Live e afiliado", "expenses": [
            {"name": "Live", "fixed_amount": "1.00"},
            {"name": "Afiliado", "percent": "10"},
        ]}]}
    result = client.post("/catalog-simulation/preview", headers=admin, json=body)
    assert result.status_code == 200, result.text
    item = result.json()["items"][0]
    assert item["status"] == "available"
    assert item["reference_price"] == "16.25"
    assert item["costs"]["material_cost"] == "0.00"
    assert item["costs"]["production_cost"] == "13.00"
    assert [row["discount_percent"] for row in item["scenarios"]] == ["0", "25"]
    assert item["scenarios"][0]["estimated_gain"] == "-2.38"
    assert item["scenarios"][0]["conditional_scenarios"][0]["gain_after_all_conditional_expenses"] == "-5.01"
    assert item["recommendation"]["announced_price"] == "31.10"
    assert item["recommendation"]["promotion"]["estimated_gain"] == "4.00"

    changed = client.post("/catalog-simulation/preview", headers=admin, json=body | {
        "pricing_override": {"strategy_key": "fixed_addition", "parameters": {"addition": "40"}}})
    assert changed.status_code == 200
    changed_item = changed.json()["items"][0]
    assert changed_item["reference_price"] == "16.25"
    assert changed_item["override_price"] == "53.00"
    assert changed_item["announced_price_used"] == "53.00"

    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Sale)) == 0
        assert db.scalar(select(func.count()).select_from(PricingRule).where(PricingRule.id == UUID(rule["id"]))) == 1


def test_catalog_simulation_batch_isolates_unavailable_products(catalog):
    client, admin, other = catalog
    product, _, _ = setup_simulation(client, admin)
    incomplete = client.post("/products", headers=admin, json={"name": "Sem composição"}).json()
    foreign = client.post("/products", headers=other, json={"name": "Outra empresa"}).json()
    response = client.post("/catalog-simulation/preview", headers=admin, json={"products": [
        {"product_id": product["id"]}, {"product_id": incomplete["id"]}, {"product_id": foreign["id"]},
    ], "discounts": ["0"]})
    assert response.status_code == 200, response.text
    result = {row["product_id"]: row for row in response.json()["items"]}
    assert result[product["id"]]["status"] == "available"
    assert result[incomplete["id"]]["status"] == "unavailable"
    assert "composição" in result[incomplete["id"]]["reason"].lower()
    assert result[foreign["id"]]["status"] == "unavailable"
    assert "não encontrado" in result[foreign["id"]]["reason"].lower()


def test_catalog_summary_is_dynamic_and_returns_each_product(catalog):
    client, admin, _ = catalog
    product, _, _ = setup_simulation(client, admin)
    response = client.get("/catalog-simulation?reference_discount=25", headers=admin)
    assert response.status_code == 200, response.text
    row = next(item for item in response.json()["items"] if item["product_id"] == product["id"])
    assert row["status"] == "available"
    assert row["total_cost"] == "13.00"
    assert row["reference_price"] == "16.25"
    assert row["reference_discount_percent"] == "25"
    assert row["reference_discount_gain"] == "-6.03"


def test_fixed_gain_rule_reference_and_discount_target_stay_fixed(catalog):
    client, admin, _ = catalog
    product, _, _ = setup_simulation(client, admin)
    rule = client.post("/pricing-rules", headers=admin, json={
        "name": "Ganho fixo", "strategy_key": "fixed_gain", "parameters": {"gain": "4.00"},
    }).json()
    assert client.patch(f"/products/{product['id']}", headers=admin,
                        json={"pricing_rule_id": rule["id"]}).status_code == 200

    result = client.post("/catalog-simulation/preview", headers=admin, json={
        "products": [{"product_id": product["id"]}], "discounts": ["0", "25"],
        "use_rule_target": True,
    })
    assert result.status_code == 200, result.text
    item = result.json()["items"][0]
    assert item["reference_price"] == "23.33"
    assert item["target_gain"] == "4.00"
    assert item["scenarios"][0]["meets_target"] is True
    assert item["scenarios"][1]["meets_target"] is False

    override = client.post("/catalog-simulation/preview", headers=admin, json={
        "products": [{"product_id": product["id"]}], "discounts": ["0"],
        "pricing_override": {"strategy_key": "fixed_gain", "parameters": {"gain": "5"}},
    })
    assert override.status_code == 200, override.text
    assert override.json()["items"][0]["override_price"] == "24.44"


def test_temporary_rule_supplies_its_target_to_recommendations_and_limits(catalog):
    client, admin, _ = catalog
    product, saved_rule, _ = setup_simulation(client, admin)
    temporary = {"strategy_key": "fixed_gain", "parameters": {"gain": "2.60"}}
    request = {
        "products": [{"product_id": product["id"]}],
        "discounts": ["0"], "promotion_discount_percent": "0",
        "pricing_override": temporary,
    }

    result = client.post("/catalog-simulation/preview", headers=admin, json=request)
    assert result.status_code == 200, result.text
    item = result.json()["items"][0]
    assert item["reference_price"] == "16.25"
    assert item["override_price"] == item["announced_price_used"]
    assert item["target_gain"] == "2.60"
    assert item["scenarios"][0]["meets_target"] is True
    assert item["recommendation"]["announced_price"] == item["override_price"]
    assert item["discount_limits"]["target_gain"]["target_gain"] == "2.60"
    assert client.get(f"/products/{product['id']}", headers=admin).json()["pricing_rule_id"] == saved_rule["id"]

    explicit = client.post("/catalog-simulation/preview", headers=admin, json=request | {
        "target_gain": {"kind": "fixed", "value": "3.10"},
    })
    assert explicit.status_code == 200, explicit.text
    explicit_item = explicit.json()["items"][0]
    assert explicit_item["target_gain"] == "3.10"
    assert Decimal(explicit_item["recommendation"]["announced_price"]) > Decimal(item["recommendation"]["announced_price"])

    with_expense = client.post("/catalog-simulation/preview", headers=admin, json=request | {
        "discounts": ["25"], "promotion_discount_percent": "25",
        "applied_expenses": [{"name": "Live", "fixed_amount": "1.00"}],
    })
    assert with_expense.status_code == 200, with_expense.text
    expense_item = with_expense.json()["items"][0]
    assert expense_item["target_gain"] == "2.60"
    assert Decimal(expense_item["recommendation"]["promotion"]["gain_after_all_conditional_expenses"]) >= Decimal("2.60")

    zero = client.post("/catalog-simulation/preview", headers=admin, json=request | {
        "pricing_override": {"strategy_key": "fixed_gain", "parameters": {"gain": "0"}},
    })
    assert zero.status_code == 200, zero.text
    zero_item = zero.json()["items"][0]
    assert zero_item["target_gain"] == "0.00"
    assert zero_item["recommendation"]["announced_price"] is not None
    assert zero_item["scenarios"][0]["meets_target"] is True

    percent_goal = client.post("/catalog-simulation/preview", headers=admin, json=request | {
        "pricing_override": {"strategy_key": "markup_percent", "parameters": {"percentage": "25"}},
    })
    assert percent_goal.status_code == 200, percent_goal.text
    percent_item = percent_goal.json()["items"][0]
    assert percent_item["target_gain"] == "3.25"
    assert percent_item["recommendation"] is not None
    assert percent_item["discount_limits"]["target_gain"]["target_gain"] == "3.25"

    no_goal = client.post("/catalog-simulation/preview", headers=admin, json=request | {
        "pricing_override": {"strategy_key": "cost_multiplier", "parameters": {"multiplier": "0.5"}},
    })
    assert no_goal.status_code == 200, no_goal.text
    no_goal_item = no_goal.json()["items"][0]
    assert no_goal_item["target_gain"] is None
    assert no_goal_item["recommendation"] is None
    assert "target_gain" not in no_goal_item["discount_limits"]


def test_catalog_simulation_uses_bounded_queries_for_product_batches(catalog):
    client, admin, _ = catalog
    first, _, _ = setup_simulation(client, admin)
    stage_link = client.get(f"/products/{first['id']}/production-stages", headers=admin).json()[0]
    second = client.post("/products", headers=admin, json={"name": "Camisa B", "sku": "CAM-02"}).json()
    assert client.post(f"/products/{second['id']}/production-stages", headers=admin,
        json={"production_stage_id": stage_link["production_stage_id"], "quantity": "2"}).status_code == 201
    statements = []
    engine = client.app.state.engine
    def record_query(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    event.listen(engine, "before_cursor_execute", record_query)
    try:
        for ids in ([first["id"]], [first["id"], second["id"]]):
            statements.clear()
            response = client.post("/catalog-simulation/preview", headers=admin,
                json={"products": [{"product_id": product_id} for product_id in ids], "discounts": ["0"]})
            assert response.status_code == 200, response.text
            if len(ids) == 1:
                one_product_query_count = len(statements)
            else:
                assert len(statements) == one_product_query_count
    finally:
        event.remove(engine, "before_cursor_execute", record_query)
