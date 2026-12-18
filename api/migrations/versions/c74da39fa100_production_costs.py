"""Add reusable production stages and product links."""
from alembic import op
import sqlalchemy as sa

import app.db.types


revision = "c74da39fa100"
down_revision = "ae50cbdd2270"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "production_stages",
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cost_per_unit", app.db.types.ScaledDecimal(scale=2), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("cost_per_unit >= 0"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "id", name="uq_production_stages_company_id"),
    )
    op.create_index("ix_production_stages_company_id", "production_stages", ["company_id"])
    op.create_index("ix_production_stages_company_name", "production_stages", ["company_id", "name"])

    op.create_table(
        "product_production_stages",
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("production_stage_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "product_id"], ["products.company_id", "products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "production_stage_id"], ["production_stages.company_id", "production_stages.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "id", name="uq_product_production_stages_company_id"),
        sa.UniqueConstraint("company_id", "product_id", "production_stage_id"),
    )
    op.create_index("ix_product_production_stages_company_id", "product_production_stages", ["company_id"])
    op.create_index("ix_product_production_stages_product_id", "product_production_stages", ["product_id"])
    op.create_index("ix_product_production_stages_production_stage_id", "product_production_stages", ["production_stage_id"])
    op.create_index("ix_product_production_stages_company_product", "product_production_stages", ["company_id", "product_id"])


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE production_stages, product_production_stages IN ACCESS EXCLUSIVE MODE")
    if bind.execute(sa.text("SELECT 1 FROM production_stages LIMIT 1")).first():
        raise RuntimeError("Cannot drop production tables while stages exist.")

    op.drop_index("ix_product_production_stages_company_product", table_name="product_production_stages")
    op.drop_index("ix_product_production_stages_production_stage_id", table_name="product_production_stages")
    op.drop_index("ix_product_production_stages_product_id", table_name="product_production_stages")
    op.drop_index("ix_product_production_stages_company_id", table_name="product_production_stages")
    op.drop_table("product_production_stages")
    op.drop_index("ix_production_stages_company_name", table_name="production_stages")
    op.drop_index("ix_production_stages_company_id", table_name="production_stages")
    op.drop_table("production_stages")
