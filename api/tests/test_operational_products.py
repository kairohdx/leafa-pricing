from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from app.modules.products.models import Product
from tests.test_companies import client, login
from tests.test_marketplace_fees import profile_body
from tests.test_materials import catalog, material
from tests.test_sales import sale


def composition(client, admin):
    resin = material(client, admin).json()
    stage = client.post("/production-stages", headers=admin,
                        json={"name": "Corte", "cost_per_unit": "2.00"}).json()
    rule = client.post("/pricing-rules", headers=admin,
                       json={"name": "Acréscimo", "strategy_key": "fixed_addition",
                             "parameters": {"addition": "5"}}).json()
    return {"name": "Peça", "sku": "PECA", "description": None, "pricing_rule_id": rule["id"],
            "materials": [{"material_id": resin["id"], "quantity": "125", "unit_code": "g"}],
            "production_stages": [{"production_stage_id": stage["id"], "quantity": "2"}]}


def test_previews_use_exact_conversion_and_do_not_write_products(catalog):
    client, admin, _ = catalog
    data = composition(client, admin)
    init = client.post("/operational/products/preview", headers=admin, json=data | {"discount": "25"})
    assert init.status_code == 200, init.text
    assert init.json() == {
        "material_cost": "8.75", "production_cost": "4.00",
        "total_cost": "12.75", "reference_price": "17.75", "effective_price": "13.31",
        "estimated_gain": None,
        "pricing": {"base_cost": "12.75", "strategy_key": "fixed_addition", "parameters": {"addition": "5", "rounding": "none"}, "status": "available", "reason": None, "price_before_adjustment": "17.75", "suggested_price": "17.75", "adjustment": "0.00", "details": {"rounding": "none", "fees_amount": "0", "resulting_margin_percent": "28.169014084507042253521126760563380281690140845070"}},
        "settlement": None,
        "reason": "Configure as taxas da sua loja para calcular o ganho estimado por venda.",
        "materials": [{"material_id": data["materials"][0]["material_id"], "cost": "8.75"}],
        "production_stages": [{"production_stage_id": data["production_stages"][0]["production_stage_id"],
                               "cost": "4.00"}],
    }
    client.post("/marketplace-fee-profiles", headers=admin, json=profile_body())
    simulated = client.post("/operational/products/preview", headers=admin, json=data | {"discount": "25"})
    assert simulated.json()["estimated_gain"] == "-0.78"
    assert simulated.json()["settlement"]["total_fees"] == "5.78"
    assert simulated.json()["settlement"]["fixed_fee"] == "4.00"
    no_composition = data | {"materials": [], "production_stages": []}
    empty = client.post("/operational/products/preview", headers=admin, json=no_composition).json()
    assert empty["material_cost"] == empty["production_cost"] == "0.00"
    assert empty["total_cost"] is None
    no_rule = data | {"pricing_rule_id": None}
    assert client.post("/operational/products/preview", headers=admin, json=no_rule).json()["reference_price"] is None
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Product)) == 0

    purchase = {"purchase_quantity": "100", "purchase_unit_code": "un", "purchase_cost": "25.30"}
    preview = client.post("/operational/materials/preview", headers=admin, json=purchase)
    assert Decimal(preview.json()["unit_cost"]) == Decimal("0.253")
    unknown = client.post("/operational/materials/preview", headers=admin, json=purchase | {"purchase_unit_code": "x"})
    assert unknown.status_code == 422
    assert unknown.json()["field_errors"] == [{"field": "body.purchase_unit_code", "code": "unknown_unit"}]


def test_reference_uses_unrounded_cost_in_preview_and_list(catalog):
    client, admin, _ = catalog
    data = composition(client, admin)
    request = data | {"materials": [data["materials"][0] | {"quantity": "0.000001"}],
                      "production_stages": []}
    preview = client.post("/operational/products/preview", headers=admin, json=request).json()
    assert preview["total_cost"] == "0.00"
    assert preview["reference_price"] == "5.01"
    created = client.post("/operational/products", headers=admin, json=request)
    assert created.status_code == 201
    listed = client.get("/operational/products", headers=admin).json()["items"][0]
    assert listed["reference_price"] == preview["reference_price"]


def test_preview_subtotals_match_catalog_and_do_not_sum_rounded_rows(catalog):
    client, admin, _ = catalog
    materials = [
        material(client, admin, sku="RES-1", purchase_quantity="200", purchase_cost="1.00").json(),
        material(client, admin, sku="RES-2", purchase_quantity="200", purchase_cost="1.00").json(),
    ]
    stages = [
        client.post("/production-stages", headers=admin, json={
            "name": f"Etapa {index}", "cost_per_unit": "1.00",
        }).json()
        for index in range(2)
    ]
    rule = client.post("/pricing-rules", headers=admin, json={
        "name": "Acréscimo zero", "strategy_key": "fixed_addition", "parameters": {"addition": "0"},
    }).json()
    request = {
        "name": "Composição fracionária", "sku": "FRAC-1", "pricing_rule_id": rule["id"],
        "materials": [
            {"material_id": item["id"], "quantity": "1", "unit_code": "kg"}
            for item in materials
        ],
        "production_stages": [
            {"production_stage_id": stage["id"], "quantity": "0.005"}
            for stage in stages
        ],
    }
    preview = client.post("/operational/products/preview", headers=admin, json=request)
    assert preview.status_code == 200, preview.text
    preview_costs = preview.json()
    assert [row["cost"] for row in preview_costs["materials"]] == ["0.01", "0.01"]
    assert [row["cost"] for row in preview_costs["production_stages"]] == ["0.01", "0.01"]
    assert preview_costs["material_cost"] == "0.01"
    assert preview_costs["production_cost"] == "0.01"
    assert preview_costs["total_cost"] == "0.02"

    created = client.post("/operational/products", headers=admin, json=request)
    assert created.status_code == 201, created.text
    edit_preview = client.post("/operational/products/preview", headers=admin, json=request | {
        "product_id": created.json()["id"],
    })
    assert edit_preview.status_code == 200, edit_preview.text
    assert edit_preview.json()["material_cost"] == preview_costs["material_cost"]
    assert edit_preview.json()["production_cost"] == preview_costs["production_cost"]
    assert edit_preview.json()["total_cost"] == preview_costs["total_cost"]
    catalog_result = client.post("/catalog-simulation/preview", headers=admin, json={
        "products": [{"product_id": created.json()["id"]}], "discounts": ["0"],
    })
    assert catalog_result.status_code == 200, catalog_result.text
    catalog_costs = catalog_result.json()["items"][0]["costs"]
    assert catalog_costs["material_cost"] == preview_costs["material_cost"]
    assert catalog_costs["production_cost"] == preview_costs["production_cost"]
    assert catalog_costs["total_cost"] == preview_costs["total_cost"]


def test_product_write_is_atomic_and_keep_link_identity(catalog):
    client, admin, other = catalog
    data = composition(client, admin)
    malformed = data | {"materials": [data["materials"][0] | {"unit_code": "m"}]}
    invalid = client.post("/operational/products", headers=admin, json=malformed)
    assert invalid.status_code == 422
    assert invalid.json()["field_errors"] == [{"field": "body.materials.0.unit_code", "code": "incompatible_unit"}]
    assert client.get("/operational/products", headers=admin).json()["total"] == 0

    response = client.post("/operational/products", headers=admin, json=data)
    assert response.status_code == 201, response.text
    created = response.json()
    duplicate = client.post("/operational/products", headers=admin, json=data)
    assert duplicate.status_code == 409
    path = f"/operational/products/{created['id']}"
    own_detail = client.get(path, headers=admin).json()
    assert own_detail["material_records"][0]["id"] == data["materials"][0]["material_id"]
    assert own_detail["pricing_rule"]["id"] == data["pricing_rule_id"]
    assert client.get(path, headers=other).status_code == 404
    assert client.put(path, headers=other, json=data).status_code == 404

    foreign = material(client, other).json()
    foreign_link = data | {"name": "Não gravado", "materials": [data["materials"][0]] + [
        {"material_id": foreign["id"], "quantity": "1", "unit_code": "kg"}]}
    invalid = client.put(path, headers=admin, json=foreign_link)
    assert invalid.status_code == 422
    assert client.get(f"/products/{created['id']}", headers=admin).json() == created
    repeated = client.put(path, headers=admin, json=data | {"materials": data["materials"] * 2})
    assert repeated.status_code == 422
    assert repeated.json()["field_errors"][0]["code"] == "duplicate"

    edited = client.put(path, headers=admin, json=data | {
        "materials": [data["materials"][0] | {"quantity": "250"}],
        "production_stages": [data["production_stages"][0] | {"quantity": "3"}],
    })
    assert edited.status_code == 200, edited.text
    assert edited.json()["materials"][0]["id"] == created["materials"][0]["id"]
    assert edited.json()["production_stages"][0]["id"] == created["production_stages"][0]["id"]
    with Session(client.app.state.engine) as db:
        changes = db.scalars(select(AuditEvent).where(AuditEvent.entity_type == "product",
                                                     AuditEvent.action == "update")).one().changes
        assert set(changes) == {"materials", "production_stages"}


def test_sku_availability_is_tenant_scoped_active_only_and_excludes_current_product(catalog):
    client, admin, other = catalog
    data = composition(client, admin)
    product = client.post("/operational/products", headers=admin, json=data).json()
    path = "/operational/products/sku-availability?sku=PECA"
    assert client.get(path, headers=admin).json() == {"available": False}
    assert client.get(path + "&exclude_product_id=" + product["id"], headers=admin).json() == {"available": True}
    assert client.get(path, headers=other).json() == {"available": True}
    client.post(f"/products/{product['id']}/archive", headers=admin)
    assert client.get(path, headers=admin).json() == {"available": True}


def test_archived_product_can_take_active_sku_but_restore_still_rejects_conflict(catalog):
    client, admin, _ = catalog
    data = composition(client, admin)
    active = client.post("/operational/products", headers=admin, json=data)
    archived = client.post("/operational/products", headers=admin, json=data | {
        "name": "Produto arquivado", "sku": "SKU-ANTIGO",
    })
    assert active.status_code == archived.status_code == 201

    archived_id = archived.json()["id"]
    assert client.post(f"/products/{archived_id}/archive", headers=admin).status_code == 200
    edited = client.put(f"/operational/products/{archived_id}", headers=admin, json=data | {
        "name": "Produto arquivado", "sku": active.json()["sku"],
    })
    assert edited.status_code == 200, edited.text
    assert edited.json()["sku"] == active.json()["sku"]

    restored = client.post(f"/products/{archived_id}/restore", headers=admin)
    assert restored.status_code == 409
    assert restored.json()["details"]["type"] == "sku_in_use"


def test_usage_counts_preview_and_removal_preserve_history(catalog):
    client, admin, other = catalog
    data = composition(client, admin)
    old = client.post("/operational/products", headers=admin, json=data).json()
    new = client.post("/operational/products", headers=admin, json=data | {"sku": None}).json()
    sale_record = sale(client, admin, [{"kind": "product", "product_id": old["id"], "quantity": "1"}]).json()
    list_result = client.get("/operational/products?page_size=1&search=PECA", headers=admin).json()
    assert list_result["total"] == 1
    listed = list_result["items"][0]
    assert listed["total_cost"] == "12.75" and listed["reference_price"] == "17.75"
    assert not listed["can_delete"]
    assert client.delete(f"/operational/products/{old['id']}", headers=admin).status_code == 409
    assert client.delete(f"/operational/products/{new['id']}", headers=other).status_code == 404
    client.post(f"/products/{new['id']}/archive", headers=admin)
    resin = client.get("/operational/materials?search=Res", headers=admin).json()["items"][0]
    stage = client.get("/operational/production-stages", headers=admin).json()["items"][0]
    assert resin["product_count"] == stage["product_count"] == 1
    assert client.get("/operational/materials", headers=other).json()["items"] == []
    resin_impact = client.get(f"/dependencies/impact/material/{resin['id']}", headers=admin).json()
    stage_impact = client.get(f"/dependencies/impact/production_stage/{stage['id']}", headers=admin).json()
    client.patch(f"/materials/{resin['id']}", headers=admin, json={"purchase_cost": "80",
        "expected_impact_revision": resin_impact["revision"]})
    client.patch(f"/production-stages/{stage['id']}", headers=admin, json={"cost_per_unit": "4",
        "expected_impact_revision": stage_impact["revision"]})
    changed = client.get("/operational/products", headers=admin).json()["items"][0]
    assert changed["total_cost"] == "18.00" and changed["reference_price"] == "23.00"
    assert client.get(f"/sales/{sale_record['id']}", headers=admin).json() == sale_record
    assert client.delete(f"/operational/products/{new['id']}", headers=admin).status_code == 204
    assert client.get(f"/materials/{resin['id']}", headers=admin).status_code == 200
    assert client.get(f"/production-stages/{stage['id']}", headers=admin).status_code == 200
    assert client.get("/operational/materials", headers=admin).json()["items"][0]["product_count"] == 1


def test_operator_read_and_preview_permissions_and_archived_dependencies(catalog):
    client, admin, _ = catalog
    data = composition(client, admin)
    product = client.post("/operational/products", headers=admin, json=data).json()
    material_id = data["materials"][0]["material_id"]
    client.post(f"/products/{product['id']}/archive", headers=admin)
    assert client.post(f"/materials/{material_id}/archive", headers=admin).status_code == 200
    assert client.post(f"/pricing-rules/{data['pricing_rule_id']}/archive", headers=admin).status_code == 200
    target = f"/operational/products/{product['id']}"
    assert client.put(target, headers=admin, json=data | {"name": "Outro nome"}).status_code == 200
    assert client.post("/operational/products", headers=admin, json=data | {"sku": None}).status_code == 422
    restored = client.post(f"/products/{product['id']}/restore", headers=admin)
    assert restored.status_code == 409 and restored.json()["details"]["type"] == "archived_dependencies"
    assert client.post("/operational/products/preview", headers=admin,
                       json=data | {"product_id": product["id"]}).status_code == 200
    client.post("/users", headers=admin, json={"username": "operator", "name": "Operator",
                "email": "operator@example.com", "password": "test-password"})
    operator = login(client, "operator")
    assert client.get("/operational/products", headers=operator).status_code == 200
    assert client.post("/operational/products/preview", headers=operator, json=data | {
        "product_id": product["id"]}).status_code == 200
    assert client.post("/operational/products", headers=operator, json=data).status_code == 403
    assert client.put(target, headers=operator, json=data).status_code == 403
    assert client.delete(target, headers=operator).status_code == 403


def test_fixed_gain_operational_preview_recalculates_with_cost_rule_and_fee_changes(catalog):
    client, admin, _ = catalog
    data = composition(client, admin)
    profile = client.post("/marketplace-fee-profiles", headers=admin, json=profile_body()).json()
    rule = client.post("/pricing-rules", headers=admin, json={
        "name": "Ganho fixo", "strategy_key": "fixed_gain", "parameters": {"gain": "2.00"},
    }).json()
    request = data | {"pricing_rule_id": rule["id"], "discount": "0"}

    initial = client.post("/operational/products/preview", headers=admin, json=request)
    assert initial.status_code == 200, initial.text
    assert initial.json()["total_cost"] == "12.75"
    assert initial.json()["reference_price"] == "20.83"
    assert initial.json()["pricing"]["strategy_key"] == "fixed_gain"
    assert initial.json()["pricing"]["parameters"]["gain"] == "2.00"
    settlement = initial.json()["settlement"]
    assert settlement["fixed_fee"] == "4.00"
    assert settlement["estimated_gain"] == initial.json()["estimated_gain"]
    assert Decimal(settlement["total_fees"]) == sum(
        Decimal(settlement[key]) for key in (
            "commission", "fixed_fee", "mandatory_percent_fee", "mandatory_fixed_fee"
        )
    )

    material_id = data["materials"][0]["material_id"]
    client.patch(f"/materials/{material_id}", headers=admin, json={"purchase_cost": "80.00"})
    changed_cost = client.post("/operational/products/preview", headers=admin, json=request).json()
    assert changed_cost["total_cost"] == "14.00"
    assert changed_cost["reference_price"] == "22.22"

    client.patch(f"/pricing-rules/{rule['id']}", headers=admin, json={
        "expected_version": 1, "parameters": {"gain": "3.00"},
    })
    changed_rule = client.post("/operational/products/preview", headers=admin, json=request).json()
    assert changed_rule["reference_price"] == "23.33"

    updated_profile = client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=admin, json={
        "bands": [{"minimum_price": "0", "maximum_price": "50", "commission_percent": "12", "fixed_fee": "4"},
                  {"minimum_price": "50", "maximum_price": None, "commission_percent": "6", "fixed_fee": "6"}],
    })
    assert updated_profile.status_code == 200, updated_profile.text
    changed_fees = client.post("/operational/products/preview", headers=admin, json=request).json()
    assert changed_fees["reference_price"] == "23.86"


def test_manual_margin_parameters_are_separate_from_profile_settlement(catalog):
    client, admin, _ = catalog
    data = composition(client, admin)
    rule = client.post("/pricing-rules", headers=admin, json={
        "name": "Margem manual", "strategy_key": "margin_fees",
        "parameters": {"margin": "20", "fees": "5", "fixed_cost": "3", "fee_source": "manual"},
    }).json()
    result = client.post("/operational/products/preview", headers=admin, json=data | {
        "pricing_rule_id": rule["id"],
    }).json()
    assert result["pricing"]["parameters"]["fees"] == "5"
    assert result["pricing"]["parameters"]["fixed_cost"] == "3"
    assert result["settlement"] is None
    assert result["estimated_gain"] is None
