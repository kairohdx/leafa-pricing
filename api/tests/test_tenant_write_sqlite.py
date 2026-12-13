from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from time import sleep
from types import SimpleNamespace
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.tenant_write import lock_company
from app.db.base import Base
from app.db.session import build_engine
from app.modules.companies.models import Company
from app.modules.identity.models import User, UserRole
from app.modules.identity.schemas import UserUpdate
from app.modules.identity import users_service
from app.modules.materials.models import Material
from app.modules.products.models import Product, ProductMaterial
from app.modules.products.operational_schemas import OperationalProductWrite
from app.modules.materials import service as materials_service
from app.modules.products import operational_service
from app.modules.units.service import seed_catalog


def test_sqlite_file_serializes_independent_tenant_writers(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'tenant-lock.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(name="Concurrency", slug="concurrency")
        db.add(company)
        db.commit()
        company_id = company.id

    first_has_lock = Event()
    release_first = Event()
    second_finished = Event()

    def first_writer():
        with Session(engine) as db:
            lock_company(db, company_id)
            db.add(Company(name="First", slug="first"))
            db.flush()
            first_has_lock.set()
            assert release_first.wait(5)
            db.commit()

    def second_writer():
        assert first_has_lock.wait(5)
        with Session(engine) as db:
            lock_company(db, company_id)
            db.add(Company(name="Second", slug="second"))
            db.commit()
        second_finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(first_writer)
        second = pool.submit(second_writer)
        assert first_has_lock.wait(5)
        sleep(0.15)
        assert not second_finished.is_set(), "second independent connection bypassed the tenant write lock"
        release_first.set()
        first.result(timeout=5)
        second.result(timeout=5)

    with Session(engine) as db:
        assert db.query(Company).filter(Company.slug.in_(["first", "second"])).count() == 2
    engine.dispose()


def test_sqlite_file_rollback_leaves_no_intermediate_write(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'tenant-rollback.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(name="Before", slug="rollback")
        db.add(company)
        db.commit()
        company_id = company.id

    with Session(engine) as db:
        lock_company(db, company_id)
        company = db.get(Company, company_id)
        company.name = "Uncommitted"
        db.flush()
        db.rollback()

    with Session(engine) as db:
        assert db.get(Company, company_id).name == "Before"
    engine.dispose()


def test_sqlite_file_concurrent_sku_creation_keeps_partial_unique_index(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'sku-race.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(name="SKU race", slug="sku-race")
        db.add(company)
        db.commit()
        company_id = company.id

    ready = Barrier(2)

    def create(name):
        with Session(engine) as db:
            ready.wait(timeout=5)
            lock_company(db, company_id)
            db.add(Product(company_id=company_id, name=name, sku="SHARED"))
            try:
                db.commit()
                return "created"
            except IntegrityError:
                db.rollback()
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(create, ["First", "Second"]))
    assert sorted(results) == ["conflict", "created"]
    with Session(engine) as db:
        assert db.query(Product).filter(Product.company_id == company_id, Product.sku == "SHARED").count() == 1
    engine.dispose()


def test_sqlite_file_concurrent_admin_changes_leave_one_active_admin(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'admin-race.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        company = Company(name="Admin race", slug="admin-race")
        db.add(company)
        db.flush()
        users = [User(company_id=company.id, username=f"admin-{index}", name=f"Admin {index}",
                      email=f"admin-{index}@example.com", phone="", password_hash="unused",
                      role=UserRole.ADMIN, is_active=True) for index in range(2)]
        actor = User(company_id=company.id, username="operator", name="Operator", email="operator@example.com",
                     phone="", password_hash="unused", role=UserRole.OPERATOR, is_active=True)
        db.add_all([*users, actor])
        db.commit()
        company_id, user_ids, actor_id = company.id, [user.id for user in users], actor.id

    ready = Barrier(2)

    def deactivate(user_id):
        with Session(engine) as db:
            ready.wait(timeout=5)
            actor = db.get(User, actor_id)
            auth = SimpleNamespace(company_id=company_id, user=actor)
            try:
                users_service.edit_user(db, auth, user_id, UserUpdate(is_active=False), "admin-race")
                return "deactivated"
            except HTTPException:
                db.rollback()
                return "protected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(deactivate, user_ids))
    assert sorted(results) == ["deactivated", "protected"]
    with Session(engine) as db:
        assert db.query(User).filter(User.company_id == company_id, User.role == UserRole.ADMIN,
            User.is_active.is_(True)).count() == 1
    engine.dispose()


def test_sqlite_file_concurrent_dependency_creation_and_archive_are_serialized(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'dependency-race.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        seed_catalog(db)
    with Session(engine) as db:
        company = Company(name="Dependency race", slug="dependency-race")
        db.add(company)
        db.flush()
        user = User(company_id=company.id, username="admin", name="Admin", email="dep@example.com", phone="",
                    password_hash="unused", role=UserRole.ADMIN, is_active=True)
        material = Material(company_id=company.id, name="Cotton", sku=None, purchase_unit_code="kg",
                            purchase_quantity=Decimal("1"), purchase_cost=Decimal("10"), notes=None)
        product = Product(company_id=company.id, name="Shirt", sku=None, description=None, pricing_rule_id=None)
        db.add_all([user, material, product])
        db.commit()
        company_id, user_id, material_id, product_id = company.id, user.id, material.id, product.id

    ready = Barrier(2)

    def add_dependency():
        with Session(engine) as db:
            user = db.get(User, user_id)
            auth = SimpleNamespace(company_id=company_id, user=user)
            ready.wait(timeout=5)
            data = OperationalProductWrite(name="Shirt", materials=[{
                "material_id": UUID(str(material_id)), "quantity": Decimal("1"), "unit_code": "kg",
            }], production_stages=[])
            try:
                operational_service.write_product(db, auth, data, "sqlite-race", product_id)
                return "linked"
            except (HTTPException, RequestValidationError):
                db.rollback()
                return "rejected"

    def archive_material():
        with Session(engine) as db:
            user = db.get(User, user_id)
            auth = SimpleNamespace(company_id=company_id, user=user)
            ready.wait(timeout=5)
            try:
                materials_service.archive(db, auth, Material, material_id, True, "sqlite-race")
                return "archived"
            except HTTPException:
                db.rollback()
                return "blocked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result(timeout=10) for future in [pool.submit(add_dependency), pool.submit(archive_material)]]
    assert sorted(results) in (["archived", "rejected"], ["blocked", "linked"])
    with Session(engine) as db:
        current_material = db.get(Material, material_id)
        linked = db.query(ProductMaterial).filter(ProductMaterial.product_id == product_id).count()
        assert (current_material.archived_at is None and linked == 1) or (current_material.archived_at is not None and linked == 0)
    engine.dispose()
