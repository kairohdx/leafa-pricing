"""Use active-only product SKUs and archive production stages.

Revision ID: a41c8d7f2a10
Revises: f03a1b2c3d4e
"""

from alembic import op
import sqlalchemy as sa


revision = "a41c8d7f2a10"
down_revision = "f03a1b2c3d4e"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        # Alembic rebuilds this table in SQLite. Disable FK enforcement during
        # the copy/drop/rename sequence, then verify all references before exit.
        bind.exec_driver_sql("PRAGMA foreign_keys=OFF")
    duplicates = bind.execute(sa.text(
        "SELECT company_id, sku FROM products WHERE sku IS NOT NULL AND archived_at IS NULL "
        "GROUP BY company_id, sku HAVING COUNT(*) > 1 LIMIT 1"
    )).first()
    if duplicates:
        raise RuntimeError("Cannot create active product SKU uniqueness: duplicate active SKU exists.")

    if bind.dialect.name == "postgresql":
        op.drop_constraint(
            "products_company_id_sku_key",
            "products",
            type_="unique",
        )
    else:
        with op.batch_alter_table("products", naming_convention={
            "uq": "uq_%(table_name)s_%(column_0_name)s_%(column_1_name)s"
        }) as batch:
            batch.drop_constraint("uq_products_company_id_sku", type_="unique")
    op.create_index(
        "uq_products_active_company_sku", "products", ["company_id", "sku"], unique=True,
        sqlite_where=sa.text("sku IS NOT NULL AND archived_at IS NULL"),
        postgresql_where=sa.text("sku IS NOT NULL AND archived_at IS NULL"),
    )
    op.add_column("production_stages", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    if bind.dialect.name == "sqlite":
        violations = bind.exec_driver_sql("PRAGMA foreign_key_check").all()
        if violations:
            raise RuntimeError(f"Migration produced invalid foreign keys: {violations[:3]}")
        bind.exec_driver_sql("PRAGMA foreign_keys=ON")


def downgrade():
    op.drop_column("production_stages", "archived_at")
    op.drop_index("uq_products_active_company_sku", table_name="products")
    duplicates = op.get_bind().execute(sa.text(
        "SELECT company_id, sku FROM products WHERE sku IS NOT NULL "
        "GROUP BY company_id, sku HAVING COUNT(*) > 1 LIMIT 1"
    )).first()
    if duplicates:
        raise RuntimeError("Cannot restore all-product SKU uniqueness while duplicate archived SKUs exist.")
    with op.batch_alter_table("products") as batch:
        batch.create_unique_constraint("uq_products_company_id_sku", ["company_id", "sku"])
