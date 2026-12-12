from decimal import Decimal

from sqlalchemy.orm import selectinload

from app.core.dependencies import tenant_statement
from app.modules.pricing.domain import (
    FeeBand,
    FeeProfile,
    PricingResult,
    StrategyParameters,
)
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.models import MarketplaceFeeProfile


def fee_profile(db, auth) -> MarketplaceFeeProfile | None:
    return db.scalar(tenant_statement(MarketplaceFeeProfile, auth).where(
        MarketplaceFeeProfile.marketplace_key == "tiktok_shop").options(
            selectinload(MarketplaceFeeProfile.bands)))


def to_domain_profile(
    profile: MarketplaceFeeProfile,
) -> FeeProfile:
    return FeeProfile(
        bands=tuple(
            FeeBand(
                minimum_price=band.minimum_price,
                maximum_price=band.maximum_price,
                commission_percent=band.commission_percent,
                fixed_fee=band.fixed_fee,
            )
            for band in profile.bands
        ),
        mandatory_percent=profile.mandatory_percent,
        mandatory_fixed_fee=profile.mandatory_fixed_fee,
        mandatory_percent_cap=profile.mandatory_percent_cap,
    )


def calculate_with_profile(
    cost: Decimal | None,
    parameters: StrategyParameters,
    profile: FeeProfile | None,
) -> PricingResult:
    if profile is None:
        return PricingEngine.calculate(cost, parameters)

    return PricingEngine.calculate(cost, parameters, profile=profile)


def capture_fee_profile(
    profile: MarketplaceFeeProfile | None,
) -> dict | None:
    if profile is None:
        return None

    return {
        "id": str(profile.id),
        "mandatory_percent": str(profile.mandatory_percent),
        "mandatory_fixed_fee": str(profile.mandatory_fixed_fee),
        "mandatory_percent_cap": (
            str(profile.mandatory_percent_cap)
            if profile.mandatory_percent_cap is not None
            else None
        ),
        "bands": [
            {
                "minimum_price": str(band.minimum_price),
                "maximum_price": (
                    str(band.maximum_price)
                    if band.maximum_price is not None
                    else None
                ),
                "commission_percent": str(band.commission_percent),
                "fixed_fee": str(band.fixed_fee),
            }
            for band in profile.bands
        ],
    }