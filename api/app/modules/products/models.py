from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID
from sqlalchemy import String, Text, ForeignKey, CheckConstraint, UniqueConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, TimestampMixin
from app.db.mixins import TenantMixin, ArchiveMixin, tenant_key, tenant_fk
from app.db.types import ScaledDecimal

if TYPE_CHECKING:
    from app.modules.production.models import ProductProductionStage
    from app.modules.pricing.models import PricingRule


class Product(TenantMixin, ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (tenant_key("products"), tenant_fk("pricing_rule_id", "pricing_rules"),
                      Index("uq_products_active_company_sku", "company_id", "sku", unique=True,
                            sqlite_where=text("sku IS NOT NULL AND archived_at IS NULL"),
                            postgresql_where=text("sku IS NOT NULL AND archived_at IS NULL")),
                      Index("ix_products_company_name", "company_id", "name"))
    name: Mapped[str] = mapped_column(String(180))
    sku: Mapped[str | None] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(Text)
    pricing_rule_id: Mapped[UUID | None] = mapped_column(index=True)
    pricing_rule: Mapped["PricingRule | None"] = relationship()
    materials: Mapped[list["ProductMaterial"]] = relationship(back_populates="product", cascade="all, delete-orphan")
    production_stages: Mapped[list["ProductProductionStage"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductProductionStage.created_at")

class ProductMaterial(TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_materials"
    __table_args__ = (tenant_key("product_materials"), tenant_fk("product_id", "products"), tenant_fk("material_id", "materials"), UniqueConstraint("company_id", "product_id", "material_id"), CheckConstraint("quantity > 0"))
    product_id: Mapped[UUID] = mapped_column(index=True)
    material_id: Mapped[UUID] = mapped_column(index=True)
    quantity: Mapped[Decimal] = mapped_column(ScaledDecimal(6))
    unit_code: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code", ondelete="RESTRICT"))
    product: Mapped[Product] = relationship(back_populates="materials")
