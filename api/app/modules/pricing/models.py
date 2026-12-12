from decimal import Decimal

from sqlalchemy import String, Text, Boolean, Integer, JSON, CheckConstraint, Index, UniqueConstraint, ForeignKeyConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from uuid import UUID
from app.db.base import Base, TimestampMixin
from app.db.mixins import TenantMixin, ArchiveMixin, tenant_key, tenant_fk
from app.db.types import ScaledDecimal


class PricingRule(TenantMixin, ArchiveMixin, TimestampMixin, Base):
    __tablename__ = "pricing_rules"
    __table_args__ = (tenant_key("pricing_rules"), CheckConstraint("version > 0"), Index("uq_pricing_active_default", "company_id", unique=True, sqlite_where=text("is_default = 1 AND archived_at IS NULL"), postgresql_where=text("is_default = true AND archived_at IS NULL")))
    name: Mapped[str] = mapped_column(String(180))
    description: Mapped[str | None] = mapped_column(Text)
    strategy_key: Mapped[str] = mapped_column(String(60))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class MarketplaceFeeProfile(TenantMixin, TimestampMixin, Base):
    __tablename__ = "marketplace_fee_profiles"
    __table_args__ = (
        tenant_key("marketplace_fee_profiles"),
        UniqueConstraint("company_id", "marketplace_key"),
        CheckConstraint("marketplace_key = 'tiktok_shop'"),
        CheckConstraint("mandatory_percent >= 0 AND mandatory_percent < 100000000"),
        CheckConstraint("mandatory_fixed_fee >= 0"),
        CheckConstraint("mandatory_percent_cap IS NULL OR mandatory_percent_cap >= 0"),
        Index("ix_marketplace_fee_profiles_company_market", "company_id", "marketplace_key"),
    )
    marketplace_key: Mapped[str] = mapped_column(String(40), default="tiktok_shop", server_default="tiktok_shop")
    mandatory_percent: Mapped[Decimal] = mapped_column(ScaledDecimal(6), default=Decimal("0"), server_default="0")
    mandatory_fixed_fee: Mapped[Decimal] = mapped_column(ScaledDecimal(2), default=Decimal("0"), server_default="0")
    mandatory_percent_cap: Mapped[Decimal | None] = mapped_column(ScaledDecimal(2))
    conditional_expenses: Mapped[list[dict]] = mapped_column(JSON, default=list, server_default="[]")
    bands: Mapped[list["MarketplaceFeeBand"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", order_by="MarketplaceFeeBand.minimum_price")


class MarketplaceFeeBand(TenantMixin, TimestampMixin, Base):
    __tablename__ = "marketplace_fee_bands"
    __table_args__ = (
        tenant_key("marketplace_fee_bands"),
        tenant_fk("profile_id", "marketplace_fee_profiles"),
        CheckConstraint("minimum_price >= 0"),
        CheckConstraint("maximum_price IS NULL OR maximum_price > minimum_price"),
        CheckConstraint("commission_percent >= 0 AND commission_percent < 100000000"),
        CheckConstraint("fixed_fee >= 0"),
        UniqueConstraint("company_id", "profile_id", "minimum_price"),
        Index("ix_marketplace_fee_bands_company_profile", "company_id", "profile_id"),
    )
    profile_id: Mapped[UUID] = mapped_column(index=True)
    minimum_price: Mapped[Decimal] = mapped_column(ScaledDecimal(2))
    maximum_price: Mapped[Decimal | None] = mapped_column(ScaledDecimal(2))
    commission_percent: Mapped[Decimal] = mapped_column(ScaledDecimal(6))
    fixed_fee: Mapped[Decimal] = mapped_column(ScaledDecimal(2))
    profile: Mapped[MarketplaceFeeProfile] = relationship(back_populates="bands")
