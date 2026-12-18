from uuid import UUID
import re
import unicodedata

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import AuthContext
from app.core.security import hash_password
from app.core.tenant_write import lock_company
from app.db.types import utc_now
from app.modules.audit.models import AuditEvent
from app.modules.companies.models import Company
from app.modules.companies.schemas import CompanyRegistration, CompanyUpdate
from app.modules.identity.models import AuthSession, User, UserRole

SLUG_MAX_ATTEMPTS = 100


def _slug_base(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii").lower()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    return (base or "empresa")[:60].rstrip("-") or "empresa"


def _is_slug_unique_violation(exc: IntegrityError) -> bool:
    original = exc.orig
    diag = getattr(original, "diag", None)
    constraint = getattr(diag, "constraint_name", None)
    if constraint in {"uq_companies_slug", "companies_slug_key"}:
        return True
    message = str(original).lower()
    return (
        "unique constraint failed: companies.slug" in message
        or "duplicate key value violates unique constraint \"uq_companies_slug\"" in message
        or "duplicate key value violates unique constraint \"companies_slug_key\"" in message
    )


def _candidate_slug(base: str, attempt: int) -> str:
    if attempt == 1:
        return base
    suffix = f"-{attempt}"
    return f"{base[:60 - len(suffix)].rstrip('-')}{suffix}"


def register(db: Session, data: CompanyRegistration, request_id: str) -> Company:
    values = data.company.model_dump(exclude={"slug"})
    base = _slug_base(data.company.name)
    with db.begin():
        connection = db.connection()
        if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
            # A SAVEPOINT issued before BEGIN is a standalone SQLite transaction.
            # Start the outer one so admin or audit failures also roll back the company.
            connection.exec_driver_sql("BEGIN")
        company = None
        for attempt in range(1, SLUG_MAX_ATTEMPTS + 1):
            candidate = _candidate_slug(base, attempt)
            try:
                with db.begin_nested():
                    company = Company(**values, slug=candidate, is_active=True)
                    db.add(company)
                    db.flush()
                break
            except IntegrityError as exc:
                if not _is_slug_unique_violation(exc):
                    raise
                if attempt == SLUG_MAX_ATTEMPTS:
                    raise HTTPException(409, "Unable to allocate a unique company identifier.") from exc
        assert company is not None
        user = User(**data.admin.model_dump(exclude={"password"}), company_id=company.id,
                    password_hash=hash_password(data.admin.password.get_secret_value()),
                    role=UserRole.ADMIN, is_active=True)
        db.add(user)
        db.flush()
        db.add(AuditEvent(company_id=company.id, actor_user_id=user.id, action="create",
                          entity_type="company", entity_id=company.id,
                          changes={"name": company.name, "slug": company.slug}, request_id=request_id))
    db.refresh(company)
    return company


def update_company(db: Session, auth: AuthContext, data: CompanyUpdate, request_id: str) -> Company:
    company = auth.user.company
    changes = {}
    for field, value in data.model_dump(exclude_unset=True).items():
        before = getattr(company, field)
        if before != value:
            changes[field] = {"before": before, "after": value}
            setattr(company, field, value)
    if changes:
        db.add(AuditEvent(company_id=company.id, actor_user_id=auth.user.id, action="update",
                          entity_type="company", entity_id=company.id,
                          changes=changes, request_id=request_id))
        db.commit()
        db.refresh(company)
    return company


def set_company_active(db: Session, company_id: UUID, active: bool) -> None:
    """Host-admin operation; never expose through tenant-admin credentials."""
    lock_company(db, company_id)
    company = db.scalar(select(Company).where(Company.id == company_id).with_for_update())
    if company is None:
        raise HTTPException(404, "Company not found.")
    if company.is_active == active:
        return
    before = company.is_active
    company.is_active = active
    if not active:
        users = select(User.id).where(User.company_id == company.id)
        db.execute(update(AuthSession).where(AuthSession.user_id.in_(users), AuthSession.revoked_at.is_(None)).values(revoked_at=utc_now()))
    db.add(AuditEvent(company_id=company.id, actor_user_id=None, action="activate" if active else "deactivate",
                      entity_type="company", entity_id=company.id,
                      changes={"is_active": {"before": before, "after": active}, "source": "host_cli"}))
    db.commit()
