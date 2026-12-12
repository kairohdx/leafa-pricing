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
    op.drop_column("marketplace_fee_profiles", "conditional_expenses")
