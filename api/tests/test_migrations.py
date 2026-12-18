from datetime import datetime, timezone
from contextlib import closing
import sqlite3
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, event, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.core.config import ROOT, get_settings
from app.db import session
from app.db.session import build_engine
from app.main import create_app
from app.scripts.start import prepare_database


INITIAL = "ae50cbdd2270"
PRODUCTION = "c74da39fa100"
CATALOG = "f02a1b2c3d4e"
EXPENSES = "f03a1b2c3d4e"
HEAD = "a41c8d7f2a10"
REVISIONS = (INITIAL, PRODUCTION, CATALOG, EXPENSES, HEAD)


def migration_config(url):
    config = Config(str(ROOT / "api/alembic.ini"))
    config.attributes["database_url"] = url
    return config


@pytest.fixture
def migration_url(tmp_path):
    return f"sqlite:///{(tmp_path / 'migration-history.db').as_posix()}"


def populate_revision(engine):
    # Reflect the actual historical columns. Financial values are raw scaled
    # integers so this fixture does not depend on the current ORM schema.
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with engine.begin() as connection:
        metadata = MetaData()
        metadata.reflect(bind=connection)

        def insert(table_name, **values):
            row_id = uuid4()
            if engine.dialect.name == "sqlite":
                row_id = row_id.hex
            connection.execute(metadata.tables[table_name].insert().values(
                id=row_id, created_at=stamp, updated_at=stamp, **values,
            ))
            return row_id

        company = insert("companies", name="Original tenant", slug="original", currency="BRL", timezone="UTC")
        other = insert("companies", name="Other tenant", slug="other", currency="BRL", timezone="UTC")
        user = insert("users", company_id=company, username="owner", name="Owner", email="owner@example.com",
                      phone="", password_hash="fixture", role="admin")
        dimension = insert("unit_dimensions", code="count", name="Count", storage_scale=0)
        insert("units_of_measure", code="un", name="Unit", symbol="un", dimension_id=dimension,
               factor_numerator=1, factor_denominator=1)
        rule = insert("pricing_rules", company_id=company, name="Rule", strategy_key="markup_percent",
                      parameters={"percentage": "25"}, version=3, is_default=True)
        material = insert("materials", company_id=company, name="Material", sku="M-1", purchase_unit_code="un",
                          purchase_quantity=2_500_000, purchase_cost=9825)
        rule_column = {"pricing_rule_id": rule} if "pricing_rule_id" in metadata.tables["products"].c else {}
        product = insert("products", company_id=company, name="Product", sku="P-1", **rule_column)
        insert("products", company_id=other, name="Other product", sku="P-1")
        insert("material_packages", company_id=company, material_id=material, name="Box",
               quantity=5_500_000, unit_code="un")
        material_link = insert("product_materials", company_id=company, product_id=product, material_id=material,
                               quantity=1_500_000, unit_code="un")
        sale = insert("sales", company_id=company, created_by_id=user, description="Recorded sale", status="completed",
                      occurred_at=stamp, pricing_rule_id=rule, rule_version=3, suggested_total=7535,
                      final_total=7390, cost_total=6010, pricing_snapshot={"rule": {"version": 3}}, currency="BRL")
        insert("sale_lines", company_id=company, sale_id=sale, kind="product", product_id=product,
               quantity=2_000_000, unit_code="un", description_snapshot="Recorded product",
               unit_cost_snapshot=30_050_000, unit_price_snapshot=37_675_000, line_total=7535)
        if "production_stages" in metadata.tables:
            stage = insert("production_stages", company_id=company, name="Stage", cost_per_unit=1509)
            links = metadata.tables["product_production_stages"]
            quantity = {"quantity": 2_750_000} if "quantity" in links.c else {}
            insert(links.name, company_id=company, product_id=product, production_stage_id=stage, **quantity)
        if "marketplace_fee_profiles" in metadata.tables:
            profiles = metadata.tables["marketplace_fee_profiles"]
            expenses = {"conditional_expenses": [{"name": "Shipping", "fixed_amount": "1.75"}]} if (
                "conditional_expenses" in profiles.c
            ) else {}
            profile = insert(profiles.name, company_id=company, marketplace_key="tiktok_shop", mandatory_percent=123_456,
                             mandatory_fixed_fee=129, mandatory_percent_cap=456, **expenses)
            insert("marketplace_fee_bands", company_id=company, profile_id=profile, minimum_price=0,
                   commission_percent=1_250_000, fixed_fee=283)
    return company, other, product, material_link


def snapshot(engine, columns=None):
    with engine.connect() as connection:
        metadata = MetaData()
        metadata.reflect(bind=connection)
        if columns is None:
            columns = {name: list(table.c.keys()) for name, table in metadata.tables.items()}
        rows = {}
        for name, names in columns.items():
            table = metadata.tables[name]
            order_by = table.c.version_num if name == "alembic_version" else table.c.id
            rows[name] = [dict(row) for row in connection.execute(
                select(*(table.c[column] for column in names)).order_by(order_by)
            ).mappings()]
        return columns, rows


def assert_upgrade_preserves_revision(url, revision):
    config = migration_config(url)
    command.upgrade(config, revision)
    engine = build_engine(url)
    try:
        company, other, product, material_link = populate_revision(engine)
        columns, rows = snapshot(engine)
        del columns["alembic_version"], rows["alembic_version"]

        command.upgrade(config, "head")
        command.check(config)
        assert snapshot(engine, columns)[1] == rows
        head_state = snapshot(engine)
        command.upgrade(config, "head")
        assert snapshot(engine) == head_state
        assert head_state[1]["alembic_version"] == [{"version_num": HEAD}]
        if revision == PRODUCTION:
            assert head_state[1]["product_production_stages"][0]["quantity"] == 1_000_000
        if revision in (INITIAL, PRODUCTION):
            assert all(row["pricing_rule_id"] is None for row in head_state[1]["products"])
        if revision == CATALOG:
            assert head_state[1]["marketplace_fee_profiles"][0]["conditional_expenses"] == []

        schema = inspect(engine)
        indexes = {idx["name"]: idx for idx in schema.get_indexes("products")}
        assert indexes["uq_products_active_company_sku"]["unique"]
        assert indexes["ix_products_pricing_rule_id"]["column_names"] == ["pricing_rule_id"]
        with engine.connect() as connection:
            if engine.dialect.name == "sqlite":
                assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
                assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            metadata = MetaData()
            metadata.reflect(bind=connection)
            products = metadata.tables["products"]
            links = metadata.tables["product_materials"]
            rule_id = head_state[1]["pricing_rules"][0]["id"]
            for operation, message in (
                (products.update().where(products.c.company_id == other).values(pricing_rule_id=rule_id), "foreign key"),
                (products.delete().where(products.c.id == product), "foreign key"),
                (links.update().where(links.c.id == material_link).values(quantity=0), "check constraint"),
            ):
                with pytest.raises(IntegrityError, match=f"(?i){message}"):
                    with connection.begin_nested():
                        connection.execute(operation)
            # Reusing a SKU is allowed after archiving, but restoring the old
            # record is still rejected while the replacement is active.
            original = next(row for row in head_state[1]["products"] if row["id"] == product)
            connection.execute(products.update().where(products.c.id == product).values(archived_at=original["updated_at"]))
            replacement_id = uuid4()
            if engine.dialect.name == "sqlite":
                replacement_id = replacement_id.hex
            connection.execute(products.insert().values(**(original | {"id": replacement_id, "company_id": company})))
            with pytest.raises(IntegrityError, match="(?i)unique constraint"):
                with connection.begin_nested():
                    connection.execute(products.update().where(products.c.id == product).values(archived_at=None))
            connection.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize("revision", REVISIONS)
def test_sqlite_upgrade_preserves_populated_revision(migration_url, revision):
    assert_upgrade_preserves_revision(migration_url, revision)


def assert_populated_round_trip(url, revision):
    config = migration_config(url)
    command.upgrade(config, revision)
    engine = build_engine(url)
    try:
        populate_revision(engine)
        before = snapshot(engine)
        command.upgrade(config, "head")
        command.downgrade(config, revision)
        assert snapshot(engine, before[0]) == before
        assert {name: set(columns) for name, columns in snapshot(engine)[0].items()} == {
            name: set(columns) for name, columns in before[0].items()
        }
        command.upgrade(config, "head")
        command.check(config)
    finally:
        engine.dispose()


@pytest.mark.parametrize("revision", REVISIONS[:-1])
def test_sqlite_downgrade_preserves_data_supported_by_target(migration_url, revision):
    assert_populated_round_trip(migration_url, revision)


DOWNGRADE_CONFLICTS = (
    pytest.param(INITIAL, "base", "unit dimensions exist", None, id="initial-data"),
    pytest.param(PRODUCTION, INITIAL, "stages exist", None, id="production-stages"),
    pytest.param(CATALOG, PRODUCTION, "profiles exist", None, id="fee-profiles"),
    pytest.param(CATALOG, PRODUCTION, "products reference them", "pricing_rule", id="pricing-rule-link"),
    pytest.param(CATALOG, PRODUCTION, "quantity other than one", "quantity", id="production-quantity"),
    pytest.param(HEAD, CATALOG, "configured expenses", None, id="expenses-across-two-revisions"),
    pytest.param(HEAD, EXPENSES, "archived stages exist", "archived_stage", id="archived-stage"),
    pytest.param(HEAD, EXPENSES, "duplicate archived SKUs", "duplicate_sku", id="archived-sku"),
)


def assert_downgrade_refuses_data_loss(url, revision, target, message, change):
    config = migration_config(url)
    command.upgrade(config, revision)
    engine = build_engine(url)
    try:
        _, _, product, _ = populate_revision(engine)
        with engine.begin() as connection:
            metadata = MetaData()
            metadata.reflect(bind=connection)
            if change in ("pricing_rule", "quantity"):
                connection.execute(metadata.tables["marketplace_fee_bands"].delete())
                connection.execute(metadata.tables["marketplace_fee_profiles"].delete())
            if change == "quantity":
                connection.execute(metadata.tables["products"].update().values(pricing_rule_id=None))
            if change == "archived_stage":
                stages = metadata.tables["production_stages"]
                connection.execute(stages.update().values(archived_at=stages.c.updated_at))
            if change == "duplicate_sku":
                products = metadata.tables["products"]
                original = dict(connection.execute(select(products).where(products.c.id == product)).mappings().one())
                archived_id = uuid4()
                if engine.dialect.name == "sqlite":
                    archived_id = archived_id.hex
                connection.execute(products.insert().values(**(original | {
                    "id": archived_id, "archived_at": original["updated_at"],
                })))
        before = snapshot(engine)
        before_indexes = inspect(engine).get_indexes("products")
        with pytest.raises(RuntimeError, match=message):
            command.downgrade(config, target)
        assert snapshot(engine) == before
        assert [(idx["name"], idx["column_names"], idx["unique"]) for idx in inspect(engine).get_indexes("products")] == [
            (idx["name"], idx["column_names"], idx["unique"]) for idx in before_indexes
        ]
    finally:
        engine.dispose()


@pytest.mark.parametrize("revision,target,message,change", DOWNGRADE_CONFLICTS)
def test_sqlite_downgrade_refuses_data_loss(migration_url, revision, target, message, change):
    assert_downgrade_refuses_data_loss(migration_url, revision, target, message, change)


def test_sqlite_failed_foreign_key_check_rolls_back_and_restores_enforcement(migration_url, monkeypatch):
    config = migration_config(migration_url)
    command.upgrade(config, PRODUCTION)
    engine = build_engine(migration_url)
    try:
        _, _, _, material_link = populate_revision(engine)
        with closing(sqlite3.connect(make_url(migration_url).database)) as driver, driver:
            driver.execute("PRAGMA foreign_keys=OFF")
            driver.execute("UPDATE product_materials SET product_id = ? WHERE id = ?", (uuid4().hex, material_link))
        before = snapshot(engine)
        enforcement_on_checkin = []

        def observe_migration_engine(url):
            migration_engine = build_engine(url)

            @event.listens_for(migration_engine, "checkin")
            def check_restored(driver, _):
                enforcement_on_checkin.append(driver.execute("PRAGMA foreign_keys").fetchone()[0])

            return migration_engine

        monkeypatch.setattr(session, "build_engine", observe_migration_engine)
        with pytest.raises(RuntimeError, match="invalid SQLite foreign keys"):
            command.upgrade(config, "head")
        assert enforcement_on_checkin == [1]
        assert snapshot(engine) == before
    finally:
        engine.dispose()


def assert_application_startup(url, monkeypatch, *, populated):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("DEMO_MODE", "false")
    get_settings.cache_clear()
    engine = build_engine(url)
    try:
        columns, rows = {}, {}
        if populated:
            command.upgrade(migration_config(url), PRODUCTION)
            populate_revision(engine)
            columns, rows = snapshot(engine)
            del columns["alembic_version"], rows["alembic_version"]
        prepare_database()
        with TestClient(create_app(get_settings())) as client:
            assert client.get("/health").json() == {"status": "ok"}
        assert snapshot(engine, columns)[1] == rows
        assert snapshot(engine)[1]["alembic_version"] == [{"version_num": HEAD}]
    finally:
        engine.dispose()
        get_settings.cache_clear()


@pytest.mark.parametrize("populated", [False, True], ids=["fresh", "populated"])
def test_application_startup_sqlite(migration_url, monkeypatch, populated):
    assert_application_startup(migration_url, monkeypatch, populated=populated)
