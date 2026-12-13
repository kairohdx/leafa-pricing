from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.db.mixins import TenantMixin, ArchiveMixin, tenant_fk, tenant_key
from app.db.types import ScaledDecimal

if TYPE_CHECKING:
    from app.modules.products.models import Product


class ProductionStage(TenantMixin, ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "production_stages"
    __table_args__ = (
        tenant_key("production_stages"),
        CheckConstraint("cost_per_unit >= 0"),
        Index("ix_production_stages_company_name", "company_id", "name"),
    )
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str | None] = mapped_column(Text)
    cost_per_unit: Mapped[Decimal] = mapped_column(ScaledDecimal(2))
    products: Mapped[list["ProductProductionStage"]] = relationship(back_populates="stage", overlaps="production_stages,product")


class ProductProductionStage(TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_production_stages"
    __table_args__ = (
        tenant_key("product_production_stages"),
        tenant_fk("product_id", "products"),
        tenant_fk("production_stage_id", "production_stages"),
        UniqueConstraint("company_id", "product_id", "production_stage_id"),
        CheckConstraint("quantity > 0"),
        Index("ix_product_production_stages_company_product", "company_id", "product_id"),
    )
    product_id: Mapped[UUID] = mapped_column(index=True)
    production_stage_id: Mapped[UUID] = mapped_column(index=True)
    quantity: Mapped[Decimal] = mapped_column(ScaledDecimal(6), default=Decimal("1"), server_default=text("1000000"))
    product: Mapped["Product"] = relationship(back_populates="production_stages", overlaps="products,stage")
    stage: Mapped[ProductionStage] = relationship(back_populates="products", overlaps="production_stages,product")
