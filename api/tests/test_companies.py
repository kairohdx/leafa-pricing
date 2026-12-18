import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock, get_ident
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.db.models import AuditEvent, Company, User
from app.main import create_app
from app.modules.companies.service import _is_slug_unique_violation, set_company_active


@pytest.fixture
def client():
    app = create_app(Settings(_env_file=None, app_env="test", database_url="sqlite://"))
    with TestClient(app) as client:
        Base.metadata.create_all(app.state.engine)
        yield client


def payload(name="first", slug=None, email=None):
    company = {"name": name}
    if slug is not None:
        company["slug"] = slug
    return {"company": company, "admin": {"username": "admin", "name": "Admin", "email": email or f"{name}@example.com", "password": "test-password"}}


def login(client, slug="first"):
    response = client.post("/auth/login", json={"email": f"{slug}@example.com", "password": "test-password"})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_register_read_update_audit_and_isolation(client):
    first = client.post("/companies", json=payload("first", email="first@example.com"))
    second = client.post("/companies", json=payload("second", email="second@example.com"))
    assert first.status_code == second.status_code == 201
    headers, other = login(client), login(client, "second")
    assert client.get("/companies/me", headers=headers).json()["id"] == first.json()["id"]
    response = client.patch("/companies/me", headers=headers, json={"name": "Updated", "timezone": "UTC"})
    assert response.status_code == 200
    assert response.json()["name"] == "Updated"
    assert client.get("/companies/me", headers=other).json()["name"] == "second"
    assert client.get(f"/companies/{first.json()['id']}", headers=other).status_code == 404
    assert client.get("/companies/me").status_code == 401
    assert client.get("/companies").status_code == 405
    assert client.delete("/companies/me", headers=headers).status_code == 405
    with Session(client.app.state.engine) as db:
        events = list(db.scalars(select(AuditEvent)))
        assert len(events) == 3
        assert "password" not in json.dumps([event.changes for event in events])
        assert events[-1].request_id == response.headers["x-request-id"]
    assert client.patch("/companies/me", headers=headers, json={}).status_code == 200
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(AuditEvent)) == 3


def test_registration_email_conflict_rolls_back_everything(client):
    assert client.post("/companies", json=payload()).status_code == 201
    data = payload("second")
    data["admin"]["email"] = "first@example.com"
    assert client.post("/companies", json=data).status_code == 409
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Company)) == 1
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent)) == 1
        assert db.scalar(select(Company.slug).where(Company.name == "second")) is None
    recovered = client.post("/companies", json=payload("second"))
    assert recovered.status_code == 201
    assert recovered.json()["slug"] == "second"


def test_operator_and_injected_fields_rejected(client):
    data = payload()
    data["admin"]["role"] = "operator"
    assert client.post("/companies", json=data).status_code == 422
    client.post("/companies", json=payload())
    headers = login(client)
    for change in ({"company_id": "invalid"}, {"is_active": False}, {"slug": "manual"}, {"name": None}, {"timezone": "Invalid/Zone"}):
        assert client.patch("/companies/me", headers=headers, json=change).status_code == 422
    with Session(client.app.state.engine) as db:
        db.scalar(select(User)).role = "operator"
        db.commit()
    assert client.get("/companies/me", headers=headers).status_code == 200
    assert client.patch("/companies/me", headers=headers, json={"name": "No"}).status_code == 403


def test_deactivation_revokes_sessions_and_reactivation_requires_login(client):
    client.post("/companies", json=payload())
    headers = login(client)
    with Session(client.app.state.engine) as db:
        company = db.scalar(select(Company))
        set_company_active(db, company.id, False)
    assert client.get("/companies/me", headers=headers).status_code == 401
    assert client.post("/auth/login", json={"email": "first@example.com", "password": "test-password"}).status_code == 401
    with Session(client.app.state.engine) as db:
        company = db.scalar(select(Company))
        set_company_active(db, company.id, True)
        set_company_active(db, company.id, True)
        assert db.scalar(select(func.count()).select_from(AuditEvent)) == 3
    assert client.get("/companies/me", headers=headers).status_code == 401
    assert client.get("/companies/me", headers=login(client)).status_code == 200


@pytest.mark.parametrize(("name", "expected"), [
    ("Ateliê São João!", "atelie-sao-joao"),
    ("!!!", "empresa"),
    ("A" * 80, "a" * 60),
])
def test_registration_generates_normalized_slug_and_ignores_legacy_slug(client, name, expected):
    response = client.post("/companies", json=payload(name, slug="legacy-valid", email=f"{expected[:10]}@example.com"))
    assert response.status_code == 201
    assert response.json()["slug"] == expected


def test_registration_same_name_gets_sequential_unique_slugs(client):
    first = client.post("/companies", json=payload("Nome Igual", email="one@example.com"))
    second = client.post("/companies", json=payload("Nome Igual", email="two@example.com"))
    third = client.post("/companies", json=payload("Nome Igual", email="three@example.com"))
    assert [first.json()["slug"], second.json()["slug"], third.json()["slug"]] == ["nome-igual", "nome-igual-2", "nome-igual-3"]


def test_slug_stays_stable_on_rename_and_patch_rejects_slug(client):
    created = client.post("/companies", json=payload("Antes", email="before@example.com"))
    headers = login(client, "before")
    updated = client.patch("/companies/me", headers=headers, json={"name": "Depois"})
    assert updated.status_code == 200
    assert updated.json()["slug"] == created.json()["slug"] == "antes"
    assert client.patch("/companies/me", headers=headers, json={"slug": "manual"}).status_code == 422


def test_long_name_collision_keeps_slug_within_limit(client):
    name = "a" * 80
    first = client.post("/companies", json=payload(name, email="long-one@example.com"))
    second = client.post("/companies", json=payload(name, email="long-two@example.com"))
    assert first.json()["slug"] == "a" * 60
    assert second.json()["slug"] == "a" * 58 + "-2"
    assert len(second.json()["slug"]) == 60


def test_slug_unique_violation_detection_is_database_specific():
    def integrity_error(message):
        return IntegrityError("insert", {}, Exception(message))

    assert _is_slug_unique_violation(integrity_error("UNIQUE constraint failed: companies.slug"))
    assert not _is_slug_unique_violation(integrity_error("UNIQUE constraint failed: users.email"))
    for name, is_slug in (("companies_slug_key", True), ("uq_companies_slug", True), ("ix_users_email", False)):
        original = Exception("localized driver message")
        original.diag = SimpleNamespace(constraint_name=name)
        assert _is_slug_unique_violation(IntegrityError("insert", {}, original)) is is_slug


def assert_concurrent_company_registration(url):
    app = create_app(Settings(_env_file=None, app_env="test", database_url=url))
    with TestClient(app) as client:
        engine = app.state.engine
        seed = client.post("/companies", json=payload("Ateliê São João", email="seed@example.com"))
        assert seed.status_code == 201
        assert seed.json()["slug"] == "atelie-sao-joao"
        requests = [
            payload("Atelie Sao Joao!", email="one@example.com"),
            payload("ATELIÊ SÃO JOÃO", email="two@example.com"),
            payload("Ateliê São João?", email="seed@example.com"),
        ]
        first_inserts = Barrier(len(requests))
        guard = Lock()
        connections = {}

        def synchronize_first_insert(connection, _cursor, statement, _parameters, _context, _executemany):
            if not statement.startswith("INSERT INTO companies "):
                return
            thread_id = get_ident()
            with guard:
                if thread_id in connections:
                    return
                connections[thread_id] = connection.connection.driver_connection
            first_inserts.wait(timeout=10)

        event.listen(engine, "before_cursor_execute", synchronize_first_insert)
        try:
            with ThreadPoolExecutor(max_workers=len(requests)) as pool:
                futures = [pool.submit(client.post, "/companies", json=data) for data in requests]
                first, second, rejected = [future.result(timeout=20) for future in futures]
        finally:
            event.remove(engine, "before_cursor_execute", synchronize_first_insert)

        assert len({id(connection) for connection in connections.values()}) == len(requests)
        assert [first.status_code, second.status_code, rejected.status_code] == [201, 201, 409]
        assert {first.json()["slug"], second.json()["slug"]} == {"atelie-sao-joao-2", "atelie-sao-joao-3"}

        first_headers = login(client, "one")
        second_headers = login(client, "two")
        assert client.get("/companies/me", headers=first_headers).json()["id"] == first.json()["id"]
        assert client.get("/companies/me", headers=second_headers).json()["id"] == second.json()["id"]
        updated = client.patch("/companies/me", headers=first_headers, json={"name": "New name"})
        assert updated.status_code == 200
        assert updated.json()["slug"] == first.json()["slug"]
        assert client.get("/companies/me", headers=second_headers).json()["name"] == second.json()["name"]

        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Company)) == 3
            assert db.scalar(select(func.count()).select_from(User)) == 3
            events = db.execute(select(AuditEvent.request_id, AuditEvent.company_id).where(
                AuditEvent.action == "create", AuditEvent.entity_type == "company",
            )).all()
            assert {request_id: str(company_id) for request_id, company_id in events} == {
                response.headers["x-request-id"]: response.json()["id"] for response in (seed, first, second)
            }


def test_sqlite_concurrent_company_registration_uses_independent_connections(tmp_path):
    from alembic import command
    from tests.test_migrations import migration_config

    url = f"sqlite:///{(tmp_path / 'company-slug-race.db').as_posix()}"
    command.upgrade(migration_config(url), "head")
    assert_concurrent_company_registration(url)
