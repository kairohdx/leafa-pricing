from decimal import Decimal

from tests.test_companies import client, login
from tests.test_materials import catalog
from tests.test_products import product
from tests.test_sales import sale


def create_stage(client, headers, **changes):
    return client.post("/production-stages", headers=headers, json={
        "name": "Estamparia", "cost_per_unit": "2.50", "description": "Frente", **changes,
    })


def link(client, headers, product_id, stage_id):
    return client.post(f"/products/{product_id}/production-stages", headers=headers,
                       json={"production_stage_id": stage_id})


def test_reusable_stages_linking_costs_and_safe_deletion(catalog):
    client, admin, other = catalog
    stage_response = create_stage(client, admin)
    assert stage_response.status_code == 201, stage_response.text
    stage = stage_response.json()
    first = product(client, admin, sku="PROD-1").json()
    second = product(client, admin, sku="PROD-2").json()

    one = link(client, admin, first["id"], stage["id"])
    two = link(client, admin, second["id"], stage["id"])
    assert one.status_code == 201 and two.status_code == 201
    assert link(client, admin, first["id"], stage["id"]).status_code == 409
    assert client.delete(f"/production-stages/{stage['id']}", headers=admin).status_code == 409
    assert client.get(f"/products/{first['id']}", headers=admin).json()["production_stages"][0]["stage"]["id"] == stage["id"]

    # The catalog cost is shared: editing it changes each product's next calculation.
    impact = client.get(f"/dependencies/impact/production_stage/{stage['id']}", headers=admin).json()
    updated = client.patch(f"/production-stages/{stage['id']}", headers=admin,
                           json={"cost_per_unit": "4.00", "expected_impact_revision": impact["revision"]})
    assert updated.status_code == 200 and updated.json()["cost_per_unit"] == "4.00"
    for product_id in (first["id"], second["id"]):
        cost = client.get(f"/products/{product_id}/cost", headers=admin).json()
        assert Decimal(cost["base_cost"]) == Decimal("4")

    assert client.delete(f"/products/{first['id']}/production-stages/{one.json()['id']}", headers=admin).status_code == 204
    assert client.get(f"/production-stages/{stage['id']}", headers=admin).status_code == 200
    assert client.get("/production-stages?search=Estamparia", headers=admin).json()["total"] == 1
    assert client.delete(f"/production-stages/{stage['id']}", headers=admin).status_code == 409
    assert client.delete(f"/products/{second['id']}/production-stages/{two.json()['id']}", headers=admin).status_code == 204
    assert client.delete(f"/production-stages/{stage['id']}", headers=admin).status_code == 204


def test_validation_permissions_tenant_archive_and_duplicate_constraints(catalog):
    client, admin, other = catalog
    product_id = product(client, admin).json()["id"]
    foreign_product = product(client, other).json()["id"]
    stage = create_stage(client, admin).json()
    foreign_stage = create_stage(client, other, name="Costura").json()

    assert link(client, admin, product_id, foreign_stage["id"]).status_code == 404
    assert link(client, other, product_id, stage["id"]).status_code == 404
    assert client.get(f"/production-stages/{stage['id']}", headers=other).status_code == 404
    assert client.patch(f"/production-stages/{stage['id']}", headers=admin, json={"name": None}).status_code == 422
    assert client.patch(f"/production-stages/{stage['id']}", headers=admin, json={"cost_per_unit": None}).status_code == 422
    assert client.patch(f"/production-stages/{stage['id']}", headers=admin, json={"description": None}).status_code == 200
    assert create_stage(client, admin, cost_per_unit="-1").status_code == 422
    assert create_stage(client, admin, name="   ").status_code == 422

    assert client.post("/users", headers=admin, json={"username": "operator", "name": "Operator",
        "email": "operator@example.com", "password": "test-password"}).status_code == 201
    operator = login(client, "operator")
    assert client.get("/production-stages", headers=operator).status_code == 200
    assert create_stage(client, operator, name="Nope").status_code == 403
    assert client.patch(f"/production-stages/{stage['id']}", headers=operator, json={"name": "Nope"}).status_code == 403
    assert client.delete(f"/production-stages/{stage['id']}", headers=operator).status_code == 403

    assert link(client, admin, product_id, stage["id"]).status_code == 201
    client.post(f"/products/{product_id}/archive", headers=admin)
    assert link(client, admin, product_id, stage["id"]).status_code == 409
    assert client.delete(f"/products/{product_id}/production-stages/{client.get(f'/products/{product_id}', headers=admin).json()['production_stages'][0]['id']}", headers=admin).status_code == 204


def test_production_stage_archive_requires_active_links_to_be_removed(catalog):
    client, admin, _ = catalog
    product_id = product(client, admin).json()["id"]
    stage = create_stage(client, admin).json()
    linked = link(client, admin, product_id, stage["id"])
    assert linked.status_code == 201
    blocked = client.post(f"/production-stages/{stage['id']}/archive", headers=admin)
    assert blocked.status_code == 409
    assert blocked.json()["details"]["total"] == 1
    assert client.delete(f"/products/{product_id}/production-stages/{linked.json()['id']}", headers=admin).status_code == 204
    assert client.post(f"/production-stages/{stage['id']}/archive", headers=admin).status_code == 200
    assert client.get("/production-stages?archived=true", headers=admin).json()["total"] == 1
    assert client.post(f"/production-stages/{stage['id']}/restore", headers=admin).status_code == 200


def test_sale_snapshot_keeps_original_stage_cost_after_catalog_edit(catalog):
    client, admin, _ = catalog
    product_record = product(client, admin).json()
    stage = create_stage(client, admin, cost_per_unit="3.25").json()
    assert link(client, admin, product_record["id"], stage["id"]).status_code == 201
    rule = client.post("/pricing-rules", headers=admin, json={"name": "markup", "strategy_key": "cost_multiplier",
        "parameters": {"multiplier": "2"}}).json()
    created = sale(client, admin, [{"kind": "product", "product_id": product_record["id"], "quantity": "1"}],
                   pricing_rule_id=rule["id"]).json()
    captured = created["pricing_snapshot"]["calculation"]["lines"][0]["cost"]["production_costs"]
    assert captured[0]["cost_per_unit"] == "3.25"

    impact = client.get(f"/dependencies/impact/production_stage/{stage['id']}", headers=admin).json()
    client.patch(f"/production-stages/{stage['id']}", headers=admin, json={"cost_per_unit": "8.00",
        "expected_impact_revision": impact["revision"]})
    assert Decimal(client.get(f"/products/{product_record['id']}/cost", headers=admin).json()["base_cost"]) == Decimal("8")
    historical = client.post("/sales/preview", headers=admin, json={"sale_id": created["id"]}).json()
    assert historical["cost_total"] == "3.25"
    completed = client.post(f"/sales/{created['id']}/complete", headers=admin).json()
    assert completed["pricing_snapshot"] == created["pricing_snapshot"]


def test_production_stage_quantity_multiplies_per_product_unit(catalog):
    client, admin, _ = catalog
    product_record = product(client, admin).json()
    stage = create_stage(client, admin, cost_per_unit="2.50").json()
    linked = client.post(f"/products/{product_record['id']}/production-stages", headers=admin,
                         json={"production_stage_id": stage["id"], "quantity": "2"})
    assert linked.status_code == 201 and linked.json()["quantity"] == "2.000000"
    cost = client.get(f"/products/{product_record['id']}/cost", headers=admin).json()
    assert Decimal(cost["base_cost"]) == Decimal("5")
    assert Decimal(cost["production_costs"][0]["cost"]) == Decimal("5")
    assert client.post(f"/products/{product_record['id']}/production-stages", headers=admin,
                       json={"production_stage_id": stage["id"], "quantity": "0"}).status_code == 422
