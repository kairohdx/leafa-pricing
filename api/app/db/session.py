from math import gcd
from pathlib import Path

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


def _physical_quantity(quantity, numerator, denominator):
    product = quantity * numerator
    divisor = gcd(product, denominator)
    return f"{product // divisor}/{denominator // divisor}"


def _lower(value):
    return value.lower() if value is not None else None


def build_engine(database_url: str):
    url = make_url(database_url)
    options = {"pool_pre_ping": True}
    if url.get_backend_name() == "sqlite":
        options["connect_args"] = {"check_same_thread": False}
        if not url.database or url.database == ":memory:":
            options["poolclass"] = StaticPool
        else:
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    elif url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, **options)
    if url.get_backend_name() == "sqlite":
        @event.listens_for(engine, "connect")
        def configure_sqlite(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.create_function("leafa_physical_quantity", 3, _physical_quantity, deterministic=True)
            connection.create_function("leafa_lower", 1, _lower, deterministic=True)
    return engine


def get_session(request: Request):
    # Services commit explicitly before returning success; exceptions roll back.
    with Session(request.app.state.engine) as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
