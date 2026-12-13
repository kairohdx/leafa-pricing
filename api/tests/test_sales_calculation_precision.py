from decimal import Decimal

import pytest

from app.modules.pricing.money import calculated_decimal, decimal
from tests.test_companies import client  # noqa: F401
from tests.test_materials import catalog, material
from tests.test_sales import sale


def test_internal_calculated_decimal_preserves_scale_above_external_limit():
    amount = "0.1234567890123456789012345"

    with pytest.raises(ValueError):
        decimal(amount)

    assert calculated_decimal(amount) == Decimal(amount)


def test_sale_flow_accepts_and_totals_a_high_precision_captured_cost(catalog):
    client, admin, _ = catalog
    material_record = material(
        client,
        admin,
        purchase_cost="1.00",
        purchase_quantity="3",
    ).json()
    rule = client.post(
        "/pricing-rules",
        headers=admin,
        json={
            "name": "Acréscimo",
            "strategy_key": "fixed_addition",
            "parameters": {"addition": "1"},
        },
    ).json()

    response = sale(
        client,
        admin,
        [
            {
                "kind": "material",
                "material_id": material_record["id"],
                "quantity": "1",
                "unit_code": "kg",
            }
        ],
        pricing_rule_id=rule["id"],
    )

    assert response.status_code == 201, response.text
    created = response.json()
    line = created["pricing_snapshot"]["calculation"]["lines"][0]
    captured_cost = line["cost"]["base_cost"]

    exponent = Decimal(captured_cost).as_tuple().exponent
    assert isinstance(exponent, int)
    assert exponent < -12
    assert created["cost_total"] == "0.33"
    assert created["lines"][0]["unit_cost_snapshot"] == "0.333333"
    assert line["pricing"]["suggested_price"] == "1.34"
    assert created["suggested_total"] == "1.34"


def test_sale_replays_captured_fee_profile_and_new_sale_uses_updated_profile(catalog):
    client, admin, _ = catalog
    material_record = material(client, admin).json()
    profile = client.post(
        "/marketplace-fee-profiles",
        headers=admin,
        json={
            "bands": [
                {
                    "minimum_price": "0",
                    "maximum_price": None,
                    "commission_percent": "10",
                    "fixed_fee": "1",
                }
            ]
        },
    ).json()
    rule = client.post(
        "/pricing-rules",
        headers=admin,
        json={
            "name": "Margem do perfil",
            "strategy_key": "margin_fees",
            "parameters": {"margin": "20", "fee_source": "profile"},
        },
    ).json()
    canonical_parameters = {
        "margin": "20",
        "fee_source": "profile",
        "rounding": "none",
    }
    assert rule["parameters"] == canonical_parameters

    product = client.post(
        "/products",
        headers=admin,
        json={"name": "Produto com perfil", "pricing_rule_id": rule["id"]},
    ).json()
    component = client.post(
        f"/products/{product['id']}/materials",
        headers=admin,
        json={"material_id": material_record["id"], "quantity": "500", "unit_code": "g"},
    )
    assert component.status_code == 201, component.text
    line = {"kind": "product", "product_id": product["id"], "quantity": "1"}
    created_response = sale(
        client,
        admin,
        [line],
        pricing_rule_id=rule["id"],
    )
    assert created_response.status_code == 201, created_response.text
    created = created_response.json()
    created_price = created["suggested_total"]
    snapshot = created["pricing_snapshot"]
    assert snapshot["rule"]["parameters"] == canonical_parameters
    assert snapshot["fee_profile"]["bands"][0]["commission_percent"] == "10.000000"
    assert snapshot["calculation"]["lines"][0]["pricing"]["parameters"] == canonical_parameters

    impact = client.get("/dependencies/impact/fees", headers=admin).json()
    updated_profile = client.patch(
        f"/marketplace-fee-profiles/{profile['id']}",
        headers=admin,
        json={
            "expected_impact_revision": impact["revision"],
            "bands": [
                {
                    "minimum_price": "0",
                    "maximum_price": None,
                    "commission_percent": "30",
                    "fixed_fee": "1",
                }
            ]
        },
    )
    assert updated_profile.status_code == 200, updated_profile.text

    historical = client.post(
        "/sales/preview",
        headers=admin,
        json={"sale_id": created["id"], "pricing_rule_id": rule["id"]},
    ).json()
    assert historical["suggested_total"] == created_price
    assert historical["lines"][0]["pricing"]["parameters"] == canonical_parameters

    new_sale = sale(
        client,
        admin,
        [line],
        pricing_rule_id=rule["id"],
    ).json()
    assert new_sale["suggested_total"] != created_price
    assert new_sale["pricing_snapshot"]["rule"]["parameters"] == canonical_parameters
    assert new_sale["pricing_snapshot"]["fee_profile"]["bands"][0]["commission_percent"] == "30.000000"
