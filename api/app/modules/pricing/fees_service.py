from decimal import Decimal

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from app.core.data_dependencies import require_impact_revision
from app.core.tenant_write import lock_company
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.dependencies import tenant_statement
from app.modules.audit.models import AuditEvent
from app.modules.pricing.models import MarketplaceFeeBand, MarketplaceFeeProfile


def validate_bands(bands, mandatory_percent, *, replacing=True):
    def field_error(kind, *path):
        raise RequestValidationError([{"loc": ("body", *path), "type": kind}])

    if not bands:
        field_error("missing", "bands")
    ordered = sorted(enumerate(bands), key=lambda row: row[1].minimum_price)
    first_index, first = ordered[0]
    if first.minimum_price != Decimal(0):
        field_error("band_start_at_zero", "bands", first_index, "minimum_price")
    for index, (original_index, band) in enumerate(ordered):
        if band.commission_percent + mandatory_percent >= 100:
            if not replacing:
                field_error("combined_rate_less_than_100", "mandatory_percent")
            field_error("combined_rate_less_than_100", "bands", original_index, "commission_percent")
        last = index == len(ordered) - 1
        if band.maximum_price is not None and band.maximum_price <= band.minimum_price:
            field_error("band_max_greater_than_min", "bands", original_index, "maximum_price")
        if last and band.maximum_price is not None:
            field_error("last_band_open_ended", "bands", original_index, "maximum_price")
        if not last and band.maximum_price != ordered[index + 1][1].minimum_price:
            field_error("bands_contiguous", "bands", original_index, "maximum_price")
    return [band for _, band in ordered]


def profile(db, auth, profile_id, *, load_bands=False, for_update=False):
    statement = tenant_statement(MarketplaceFeeProfile, auth).where(MarketplaceFeeProfile.id == profile_id)
    if load_bands:
        statement = statement.options(selectinload(MarketplaceFeeProfile.bands))
    if for_update:
        statement = statement.with_for_update()
    record = db.scalar(statement)
    if record is None:
        raise HTTPException(404, "Marketplace fee profile not found.")
    return record


def list_profiles(db, auth):
    return list(db.scalars(tenant_statement(MarketplaceFeeProfile, auth).options(
        selectinload(MarketplaceFeeProfile.bands)).order_by(MarketplaceFeeProfile.marketplace_key)))


def audit(db, auth, record, action, changes, request_id):
    db.add(AuditEvent(company_id=auth.company_id, actor_user_id=auth.user.id,
                      entity_type="marketplace_fee_profile", entity_id=record.id,
                      action=action, changes=changes, request_id=request_id))


def make_bands(inputs, company_id, profile_id):
    return [MarketplaceFeeBand(company_id=company_id, profile_id=profile_id, **item.model_dump())
            for item in inputs]


def create_profile(db, auth, data, request_id):
    bands = validate_bands(data.bands, data.mandatory_percent)
    existing = db.scalar(tenant_statement(MarketplaceFeeProfile, auth).where(
        MarketplaceFeeProfile.marketplace_key == data.marketplace_key))
    if existing is not None:
        raise HTTPException(409, "A TikTok Shop fee profile already exists for this company.")
    record = MarketplaceFeeProfile(company_id=auth.company_id,
        marketplace_key=data.marketplace_key, mandatory_percent=data.mandatory_percent,
        mandatory_fixed_fee=data.mandatory_fixed_fee,
        mandatory_percent_cap=data.mandatory_percent_cap,
        conditional_expenses=[item.model_dump(mode="json") for item in data.conditional_expenses])
    db.add(record)
    try:
        db.flush()
        record.bands.extend(make_bands(bands, auth.company_id, record.id))
        audit(db, auth, record, "create", data.model_dump(mode="json"), request_id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Fee profile conflicts with an existing configuration.") from None
    return profile(db, auth, record.id, load_bands=True)


def update_profile(db, auth, profile_id, data, request_id):
    lock_company(db, auth.company_id)
    record = profile(db, auth, profile_id, load_bands=True, for_update=True)
    values = data.model_dump(exclude_unset=True, exclude={"expected_impact_revision"})
    next_percent = values.get("mandatory_percent", record.mandatory_percent)
    bands = validate_bands(data.bands if data.bands is not None else record.bands, next_percent,
                           replacing=data.bands is not None)
    band_fields = ("minimum_price", "maximum_price", "commission_percent", "fixed_fee")
    old_bands = [{key: getattr(row, key) for key in band_fields} for row in record.bands]
    new_bands = [item.model_dump() for item in bands] if data.bands is not None else old_bands
    expenses = ([item.model_dump(mode="json") for item in data.conditional_expenses]
                if data.conditional_expenses is not None else None)
    scalar_change = any(field in values and getattr(record, field) != values[field]
                        for field in ("mandatory_percent", "mandatory_fixed_fee", "mandatory_percent_cap"))
    bands_change = data.bands is not None and old_bands != new_bands
    expenses_change = expenses is not None and record.conditional_expenses != expenses
    if scalar_change or bands_change or expenses_change:
        require_impact_revision(db, auth.company_id, "fees", None, data.expected_impact_revision)
    changes = {}
    for field in ("mandatory_percent", "mandatory_fixed_fee", "mandatory_percent_cap"):
        if field in values and getattr(record, field) != values[field]:
            before = getattr(record, field)
            after = values[field]
            changes[field] = {"before": str(before) if before is not None else None,
                              "after": str(after) if after is not None else None}
            setattr(record, field, after)
    if expenses is not None:
        if record.conditional_expenses != expenses:
            changes["conditional_expenses"] = {"before": record.conditional_expenses, "after": expenses}
            record.conditional_expenses = expenses
    if data.bands is not None:
        if old_bands != new_bands:
            record.bands.clear()
            db.flush()
            record.bands.extend(make_bands(bands, auth.company_id, record.id))
            changes["bands"] = {
                "before": [{key: str(value) if value is not None else None for key, value in row.items()}
                           for row in old_bands],
                "after": [item.model_dump(mode="json") for item in bands],
            }
    if changes:
        audit(db, auth, record, "update", changes, request_id)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Fee profile update conflicts with an existing configuration.") from None
    return profile(db, auth, record.id, load_bands=True)


def delete_profile(db, auth, profile_id, request_id):
    record = profile(db, auth, profile_id, load_bands=True, for_update=True)
    audit(db, auth, record, "delete", {"marketplace_key": record.marketplace_key}, request_id)
    db.delete(record)
    db.commit()
