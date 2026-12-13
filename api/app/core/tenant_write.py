from sqlalchemy import update

from app.modules.companies.models import Company


def lock_company(db, company_id):
    """Serialize dependency checks and writes within one tenant on SQLite/PostgreSQL."""
    db.execute(update(Company).where(Company.id == company_id).values(updated_at=Company.updated_at))
    db.expire_all()
