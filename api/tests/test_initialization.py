from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.config import ROOT, Settings
from app.db.base import Base
from app.db.session import build_engine
from app.modules.companies.models import Company
from app.modules.materials.models import Material
from app.modules.products.models import Product, ProductMaterial
from app.modules.units.service import seed_catalog


def test_settings():
    assert (ROOT / "api").is_dir()
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", database_url="sqlite://", demo_mode=False)
    assert Settings(_env_file=None, app_env="production", database_url="sqlite://", demo_mode=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, session_hours=0)


def test_migration_upgrade_check_downgrade(tmp_path):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    config = Config(str(ROOT / "api/alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
    engine = build_engine(url)
    assert set(Base.metadata.tables) <= set(inspect(engine).get_table_names())
    engine.dispose()
    command.downgrade(config, "base")
    engine = build_engine(url)
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


def test_sqlite_product_migration_preserves_existing_dependencies(tmp_path):
    url = f"sqlite:///{(tmp_path / 'migration-data.db').as_posix()}"
    config = Config(str(ROOT / "api/alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "f03a1b2c3d4e")

    engine = build_engine(url)
    with Session(engine) as db, db.begin():
        seed_catalog(db)
        company = Company(name="Migration", slug="migration-data")
        db.add(company)
        db.flush()
        material = Material(company_id=company.id, name="Material", purchase_unit_code="kg",
                            purchase_quantity="1", purchase_cost="10")
        product = Product(company_id=company.id, name="Produto", sku="PROD")
        db.add_all([material, product])
        db.flush()
        db.add(ProductMaterial(company_id=company.id, product_id=product.id, material_id=material.id,
                               quantity="1", unit_code="g"))
        product_id = product.id
    engine.dispose()

    command.upgrade(config, "head")
    engine = build_engine(url)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql(
            "SELECT count(*) FROM product_materials WHERE product_id = ?", (product_id.hex,)
        ).scalar_one() == 1
    engine.dispose()
