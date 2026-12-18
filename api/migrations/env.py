from alembic import context

from app.core.config import get_settings
from app.db.base import Base
from app.db import models  # noqa: F401
from app.db.session import build_engine

config = context.config
database_url = config.attributes.get("database_url") or get_settings().database_url


def run_sqlite_migrations(connection):
    # SQLite batch operations replace parent tables. This connection belongs
    # exclusively to Alembic, and foreign_keys can only change outside a transaction.
    driver = connection.connection.driver_connection
    driver.execute("PRAGMA foreign_keys=OFF")
    try:
        if driver.execute("PRAGMA foreign_keys").fetchone()[0] != 0:
            raise RuntimeError("Could not suspend SQLite foreign key enforcement for migrations.")
        with connection.begin():
            # Explicit BEGIN makes DDL and the Alembic version update atomic,
            # including on sqlite3 connections using legacy transaction control.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True,
                              render_as_batch=True, transactional_ddl=True)
            context.run_migrations()
            violations = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchmany(3)
            if violations:
                raise RuntimeError(f"Migration produced invalid SQLite foreign keys: {violations}")
    finally:
        driver.execute("PRAGMA foreign_keys=ON")
        if driver.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise RuntimeError("Could not restore SQLite foreign key enforcement after migrations.")


if context.is_offline_mode():
    context.configure(url=database_url, target_metadata=Base.metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = build_engine(database_url)
    try:
        with engine.connect() as connection:
            if connection.dialect.name == "sqlite":
                run_sqlite_migrations(connection)
            else:
                context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
                with context.begin_transaction():
                    context.run_migrations()
    finally:
        engine.dispose()
