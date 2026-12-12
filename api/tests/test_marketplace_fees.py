from decimal import Decimal

from tests.test_companies import client, login
from tests.test_materials import catalog


def band(minimum, maximum, percent, fixed):
    return {"minimum_price": minimum, "maximum_price": maximum,
            "commission_percent": percent, "fixed_fee": fixed}


def profile_body(**changes):
    return {"marketplace_key": "tiktok_shop", "bands": [
        band("0.00", "50.00", "10", "4.00"),
        band("50.00", None, "6", "6.00"),
    ], **changes}


def test_fee_profile_crud_validation_and_tenant_isolation(catalog):
    client, admin, other = catalog
    created = client.post("/marketplace-fee-profiles", headers=admin, json=profile_body(
        mandatory_percent="6", mandatory_fixed_fee="1", mandatory_percent_cap="50"))
    assert created.status_code == 201, created.text
    profile = created.json()
    assert len(profile["bands"]) == 2
    assert Decimal(profile["mandatory_percent"]) == Decimal("6")
    assert client.post("/marketplace-fee-profiles", headers=admin,
                       json=profile_body()).status_code == 409
    assert client.get(f"/marketplace-fee-profiles/{profile['id']}", headers=other).status_code == 404
    assert client.get("/marketplace-fee-profiles", headers=other).json() == []
    assert client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=admin,
                        json={"mandatory_percent": None}).status_code == 422
    assert client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=admin,
                        json={"mandatory_percent_cap": None}).status_code == 200

    gap = profile_body(bands=[band("0.00", "40.00", "10", "4.00"),
                              band("50.00", None, "6", "6.00")])
    overlap = profile_body(bands=[band("0.00", "50.01", "10", "4.00"),
                                  band("50.00", None, "6", "6.00")])
    missing_open_end = profile_body(bands=[band("0.00", "100.00", "10", "4.00")])
    invalid_gap = client.post("/marketplace-fee-profiles", headers=admin, json=gap)
    assert invalid_gap.status_code == 422
    assert invalid_gap.json()["field_errors"] == [{"field": "body.bands.0.maximum_price", "code": "bands_contiguous"}]
    assert client.post("/marketplace-fee-profiles", headers=admin, json=overlap).status_code == 422
    assert client.post("/marketplace-fee-profiles", headers=admin, json=missing_open_end).status_code == 422
    assert client.post("/marketplace-fee-profiles", headers=other, json=profile_body()).status_code == 201

    assert client.post("/users", headers=admin, json={"username": "operator", "name": "Operator",
        "email": "operator@example.com", "password": "test-password"}).status_code == 201
    operator = login(client, "operator")
    assert client.get("/marketplace-fee-profiles", headers=operator).status_code == 200
    assert client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=operator,
                        json={"mandatory_fixed_fee": "2.00"}).status_code == 403

    assert client.delete(f"/marketplace-fee-profiles/{profile['id']}", headers=admin).status_code == 204
    assert client.get(f"/marketplace-fee-profiles/{profile['id']}", headers=admin).status_code == 404


def test_profile_update_replaces_complete_band_set(catalog):
    client, admin, _ = catalog
    profile = client.post("/marketplace-fee-profiles", headers=admin, json=profile_body()).json()
    updated_bands = [band("0.00", "40.00", "9.5", "3.50"), band("40.00", None, "5", "5.00")]
    updated = client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=admin,
                           json={"bands": updated_bands})
    assert updated.status_code == 200, updated.text
    assert updated.json()["bands"][0]["maximum_price"] == "40.00"
    assert Decimal(updated.json()["bands"][0]["commission_percent"]) == Decimal("9.5")
    same = client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=admin,
                        json={"bands": list(reversed(updated_bands))})
    assert same.status_code == 200
    assert same.json()["bands"] == updated.json()["bands"]
    invalid_rate = client.patch(f"/marketplace-fee-profiles/{profile['id']}", headers=admin,
                                json={"mandatory_percent": "99"})
    assert invalid_rate.status_code == 422
    assert invalid_rate.json()["field_errors"] == [
        {"field": "body.mandatory_percent", "code": "combined_rate_less_than_100"}]


def test_conditional_expenses_belong_to_profile_and_are_replaced_explicitly(catalog):
    client, admin, other = catalog
    freight = {"name": "Frete", "fixed_amount": "7.45"}
    live = {"name": "Live", "percent": "2.123456", "percent_cap": "8.99"}
    response = client.post("/marketplace-fee-profiles", headers=admin,
                           json=profile_body(conditional_expenses=[freight, live]))
    assert response.status_code == 201, response.text
    created = response.json()
    path = f"/marketplace-fee-profiles/{created['id']}"
    expenses = created["conditional_expenses"]
    assert expenses == [freight | {"percent": "0", "percent_cap": None},
                        live | {"fixed_amount": "0"}]
    assert client.get(path, headers=other).status_code == 404
    assert client.patch(path, headers=admin, json={"conditional_expenses": None}).status_code == 422
    repeated = client.patch(path, headers=admin,
                            json={"conditional_expenses": [freight, freight | {"name": " frete "}]})
    assert repeated.status_code == 422
    too_precise = client.patch(path, headers=admin,
                               json={"conditional_expenses": [live | {"percent": "2.1234567"}]})
    assert too_precise.status_code == 422
    assert client.patch(path, headers=admin, json={"mandatory_fixed_fee": "1"}).json()["conditional_expenses"] == expenses
    assert client.patch(path, headers=admin, json={"conditional_expenses": []}).json()["conditional_expenses"] == []
