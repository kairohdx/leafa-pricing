"""Run only against a disposable PostgreSQL database provided by CI."""
import os
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import ROOT
from app.db.models import Company, Service, User, Sale
from app.db.session import build_engine
from tests.test_companies import assert_concurrent_company_registration
from tests.test_migrations import (
    DOWNGRADE_CONFLICTS, REVISIONS, assert_application_startup, assert_downgrade_refuses_data_loss,
    assert_populated_round_trip, assert_upgrade_preserves_revision, migration_config,
)
from tests.test_operational_group_pricing import assert_grouping


pytestmark = pytest.mark.skipif(not os.environ.get("TEST_POSTGRES_URL"), reason="Requires disposable PostgreSQL database")


@pytest.fixture
def postgres_url():
    url = make_url(os.environ["TEST_POSTGRES_URL"])
    schema = f"leafa_test_{uuid4().hex}"
    engine = build_engine(url.render_as_string(hide_password=False))
    try:
        with engine.begin() as db:
            db.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        try:
            options = f"{url.query.get('options', '')} -csearch_path={schema}".strip()
            yield url.update_query_dict({"options": options}).render_as_string(hide_password=False)
        finally:
            with engine.begin() as db:
                db.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
    finally:
        engine.dispose()


def test_postgresql_migration_money_and_tenant_constraints(postgres_url):
    url = postgres_url
    config = Config(str(ROOT / "api/alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    command.check(config)
    engine = build_engine(url)
    try:
        with Session(engine) as db:
            first = Company(name="First", slug=str(uuid4()))
            second = Company(name="Second", slug=str(uuid4()))
            db.add_all([first, second])
            db.flush()
            service = Service(company_id=first.id, name="Service", base_price=Decimal("12.34"))
            user = User(company_id=first.id, username="test", name="Test", email=f"{uuid4()}@example.com", phone="", password_hash="test", role="admin")
            db.add_all([service, user])
            db.flush()
            db.refresh(service)
            assert service.base_price == Decimal("12.34")
            assert service.created_at.utcoffset().total_seconds() == 0
            assert db.scalar(text("SELECT base_price FROM services WHERE id=:id"), {"id": service.id}) == 1234
            db.add(Sale(company_id=second.id, created_by_id=user.id, description="Cross tenant", final_total=Decimal("1")))
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()
    finally:
        engine.dispose()
    command.downgrade(config, "base")


def test_postgresql_grouping_parity(postgres_url):
    url = postgres_url
    config = Config(str(ROOT / "api/alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = build_engine(url)
    try:
        with Session(engine) as db:
            assert_grouping(db)
    finally:
        engine.dispose()
        command.downgrade(config, "base")


@pytest.mark.parametrize("revision", REVISIONS)
def test_postgresql_upgrade_preserves_populated_revision(postgres_url, revision):
    assert_upgrade_preserves_revision(postgres_url, revision)


@pytest.mark.parametrize("revision", REVISIONS[:-1])
def test_postgresql_downgrade_preserves_data_supported_by_target(postgres_url, revision):
    assert_populated_round_trip(postgres_url, revision)


@pytest.mark.parametrize("revision,target,message,change", DOWNGRADE_CONFLICTS)
def test_postgresql_downgrade_refuses_data_loss(postgres_url, revision, target, message, change):
    assert_downgrade_refuses_data_loss(postgres_url, revision, target, message, change)


def test_postgresql_concurrent_company_registration_uses_independent_connections(postgres_url):
    command.upgrade(migration_config(postgres_url), "head")
    assert_concurrent_company_registration(postgres_url)


@pytest.mark.parametrize("populated", [False, True], ids=["fresh", "populated"])
def test_application_startup_postgresql(postgres_url, monkeypatch, populated):
    assert_application_startup(postgres_url, monkeypatch, populated=populated)
