from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.core.dependencies import AdminAuth, CurrentAuth, Database
from app.modules.pricing import fees_service
from app.modules.pricing.fee_schemas import MarketplaceFeeProfileCreate, MarketplaceFeeProfileRead, MarketplaceFeeProfileUpdate


router = APIRouter(prefix="/marketplace-fee-profiles", tags=["Marketplace fees"])


@router.get("", response_model=list[MarketplaceFeeProfileRead])
def list_profiles(db: Database, auth: CurrentAuth):
    return fees_service.list_profiles(db, auth)


@router.post("", response_model=MarketplaceFeeProfileRead, status_code=201)
def create_profile(data: MarketplaceFeeProfileCreate, request: Request, db: Database, auth: AdminAuth):
    return fees_service.create_profile(db, auth, data, request.state.request_id)


@router.get("/{profile_id}", response_model=MarketplaceFeeProfileRead)
def read_profile(profile_id: UUID, db: Database, auth: CurrentAuth):
    return fees_service.profile(db, auth, profile_id, load_bands=True)


@router.patch("/{profile_id}", response_model=MarketplaceFeeProfileRead)
def update_profile(profile_id: UUID, data: MarketplaceFeeProfileUpdate, request: Request,
                   db: Database, auth: AdminAuth):
    return fees_service.update_profile(db, auth, profile_id, data, request.state.request_id)


@router.delete("/{profile_id}", status_code=204)
def delete_profile(profile_id: UUID, request: Request, db: Database, auth: AdminAuth):
    fees_service.delete_profile(db, auth, profile_id, request.state.request_id)
    return Response(status_code=204)
