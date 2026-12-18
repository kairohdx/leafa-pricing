"""Add product rule links, repeated stages and editable marketplace fees."""
from alembic import op
import sqlalchemy as sa

import app.db.types


revision = "f02a1b2c3d4e"
down_revision = "c74da39fa100"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("pricing_rule_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_products_company_pricing_rule",
            "pricing_rules",
            ["company_id", "pricing_rule_id"],
            ["company_id", "id"],
            ondelete="RESTRICT",
        )
    op.create_index("ix_products_pricing_rule_id", "products", ["pricing_rule_id"], unique=False)

    with op.batch_alter_table("product_production_stages") as batch:
        batch.add_column(sa.Column("quantity", app.db.types.ScaledDecimal(scale=6),
                                   server_default=sa.text("1000000"), nullable=False))
        batch.create_check_constraint("ck_product_production_stages_quantity", "quantity > 0")

    op.create_table(
        "marketplace_fee_profiles",
        sa.Column("marketplace_key", sa.String(length=40), server_default="tiktok_shop", nullable=False),
        sa.Column("mandatory_percent", app.db.types.ScaledDecimal(scale=6), server_default="0", nullable=False),
        sa.Column("mandatory_fixed_fee", app.db.types.ScaledDecimal(scale=2), server_default="0", nullable=False),
        sa.Column("mandatory_percent_cap", app.db.types.ScaledDecimal(scale=2), nullable=True),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("marketplace_key = 'tiktok_shop'"),
        sa.CheckConstraint("mandatory_percent >= 0 AND mandatory_percent < 100000000"),
        sa.CheckConstraint("mandatory_fixed_fee >= 0"),
        sa.CheckConstraint("mandatory_percent_cap IS NULL OR mandatory_percent_cap >= 0"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "id", name="uq_marketplace_fee_profiles_company_id"),
        sa.UniqueConstraint("company_id", "marketplace_key"),
    )
    op.create_index("ix_marketplace_fee_profiles_company_id", "marketplace_fee_profiles", ["company_id"])
    op.create_index("ix_marketplace_fee_profiles_company_market", "marketplace_fee_profiles", ["company_id", "marketplace_key"])

    op.create_table(
        "marketplace_fee_bands",
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("minimum_price", app.db.types.ScaledDecimal(scale=2), nullable=False),
        sa.Column("maximum_price", app.db.types.ScaledDecimal(scale=2), nullable=True),
        sa.Column("commission_percent", app.db.types.ScaledDecimal(scale=6), nullable=False),
        sa.Column("fixed_fee", app.db.types.ScaledDecimal(scale=2), nullable=False),
        sa.Column("company_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.types.UTCDateTime(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("minimum_price >= 0"),
        sa.CheckConstraint("maximum_price IS NULL OR maximum_price > minimum_price"),
        sa.CheckConstraint("commission_percent >= 0 AND commission_percent < 100000000"),
        sa.CheckConstraint("fixed_fee >= 0"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["company_id", "profile_id"], ["marketplace_fee_profiles.company_id", "marketplace_fee_profiles.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "id", name="uq_marketplace_fee_bands_company_id"),
        sa.UniqueConstraint("company_id", "profile_id", "minimum_price"),
    )
    op.create_index("ix_marketplace_fee_bands_company_id", "marketplace_fee_bands", ["company_id"])
    op.create_index("ix_marketplace_fee_bands_profile_id", "marketplace_fee_bands", ["profile_id"])
    op.create_index("ix_marketplace_fee_bands_company_profile", "marketplace_fee_bands", ["company_id", "profile_id"])


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql(
            "LOCK TABLE marketplace_fee_profiles, marketplace_fee_bands, products, "
            "product_production_stages IN ACCESS EXCLUSIVE MODE"
        )
    if bind.execute(sa.text("SELECT 1 FROM marketplace_fee_profiles LIMIT 1")).first():
        raise RuntimeError("Cannot drop marketplace fee tables while profiles exist.")
    if bind.execute(sa.text("SELECT 1 FROM products WHERE pricing_rule_id IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Cannot drop product pricing rules while products reference them.")
    if bind.execute(sa.text("SELECT 1 FROM product_production_stages WHERE quantity <> 1000000 LIMIT 1")).first():
        raise RuntimeError("Cannot drop stage quantities while links use a quantity other than one.")

    op.drop_index("ix_marketplace_fee_bands_company_profile", table_name="marketplace_fee_bands")
    op.drop_index("ix_marketplace_fee_bands_profile_id", table_name="marketplace_fee_bands")
    op.drop_index("ix_marketplace_fee_bands_company_id", table_name="marketplace_fee_bands")
    op.drop_table("marketplace_fee_bands")
    op.drop_index("ix_marketplace_fee_profiles_company_market", table_name="marketplace_fee_profiles")
    op.drop_index("ix_marketplace_fee_profiles_company_id", table_name="marketplace_fee_profiles")
    op.drop_table("marketplace_fee_profiles")
    with op.batch_alter_table("product_production_stages") as batch:
        batch.drop_constraint("ck_product_production_stages_quantity", type_="check")
        batch.drop_column("quantity")
    op.drop_index("ix_products_pricing_rule_id", table_name="products")
    with op.batch_alter_table("products") as batch:
        batch.drop_constraint("fk_products_company_pricing_rule", type_="foreignkey")
        batch.drop_column("pricing_rule_id")
