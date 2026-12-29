from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from app.db.session import get_db
from app.models.complaint import Complaint
from app.schemas.complaint import (
    ComplaintCreate,
    ComplaintRead,
    ComplaintStatusCheck,
    ComplaintStatusRead,
)
from app.services.guard import challenge
from app.services.intake import limit, normalize, save

router = APIRouter(prefix="/api/complaints", tags=["complaints"])


@router.post("/", response_model=ComplaintRead, status_code=201)
async def submit(request: Request, data: ComplaintCreate, db=Depends(get_db)):
    await challenge(request, data.turnstile_token)
    if data.photo_url:
        raise HTTPException(422, "Muat naik foto melalui borang.")
    return await save(
        db,
        request,
        data.category_id,
        data.location,
        data.description,
        data.name,
        data.phone,
        data.consent,
    )


@router.post("/status", response_model=ComplaintStatusRead)
async def status(request: Request, data: ComplaintStatusCheck, db=Depends(get_db)):
    await limit(db, request, "status", 20)
    await challenge(request, data.turnstile_token)
    c = await db.scalar(
        select(Complaint).where(
            Complaint.reference_number == data.reference_number.strip().upper(),
            Complaint.phone == normalize(data.phone),
        )
    )
    if not c:
        raise HTTPException(404, "Aduan tidak ditemui.")
    return dict(reference_number=c.reference_number, status=c.status, public_updates=[])
