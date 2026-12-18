"""Store selectable expenses on the existing commercial profile."""
from alembic import op
import sqlalchemy as sa


revision = "f03a1b2c3d4e"
down_revision = "f02a1b2c3d4e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("marketplace_fee_profiles",
                  sa.Column("conditional_expenses", sa.JSON(), server_default="[]", nullable=False))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.exec_driver_sql("LOCK TABLE marketplace_fee_profiles IN ACCESS EXCLUSIVE MODE")
    expenses = sa.column("conditional_expenses", sa.JSON())
    profiles = sa.table("marketplace_fee_profiles", expenses)
    if any(value != [] for value in bind.scalars(sa.select(expenses).select_from(profiles))):
        raise RuntimeError("Cannot drop conditional expenses while profiles have configured expenses.")
    op.drop_column("marketplace_fee_profiles", "conditional_expenses")
