import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user, require_role
from app.core.rate_limit import check_rate_limit
from app.models.complaint import Complaint, ComplaintCategory, ComplaintUpdate
from app.models.user import User
from app.schemas.complaint import (
    ComplaintCreate,
    ComplaintRead,
    ComplaintStatusCheck,
    ComplaintStatusRead,
)

router = APIRouter(prefix="/api/complaints", tags=["complaints"])


@router.post("/", response_model=ComplaintRead, status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    complaint_in: ComplaintCreate,
    db: AsyncSession = Depends(get_db),
    _rate_ok: bool = Depends(lambda: True),
):
    if not await check_rate_limit(db, f"complaint:{complaint_in.phone}", 5, 3600):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    ref = "MERU" + uuid.uuid4().hex[:8].upper()
    complaint = Complaint(
        reference_number=ref,
        category_id=complaint_in.category_id,
        location=complaint_in.location,
        description=complaint_in.description,
        name=complaint_in.name,
        phone=complaint_in.phone,
        consent=complaint_in.consent,
        photo_url=complaint_in.photo_url,
        status="new",
    )
    db.add(complaint)
    await db.commit()
    await db.refresh(complaint)
    return complaint


@router.get("/{reference_number}", response_model=ComplaintRead)
async def get_complaint(
    reference_number: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(Complaint).where(Complaint.reference_number == reference_number)
    )
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    if current_user.role == "public" and complaint.phone != current_user.phone:
        raise HTTPException(status_code=403, detail="Not allowed to view this complaint")
    return complaint


@router.post("/status", response_model=ComplaintStatusRead)
async def check_status(
    check_in: ComplaintStatusCheck,
    db: AsyncSession = Depends(get_db),
):
    if not await check_rate_limit(db, f"status:{check_in.phone}", 10, 3600):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    result = await db.execute(
        select(Complaint).where(
            Complaint.reference_number == check_in.reference_number,
            Complaint.phone == check_in.phone,
        )
    )
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    updates = [
        u.note
        for u in complaint.updates
        if u.public_update
    ]
    return ComplaintStatusRead(
        reference_number=complaint.reference_number,
        status=complaint.status,
        public_updates=updates,
    )


@router.patch("/{reference_number}/status")
async def update_status(
    reference_number: str,
    status_in: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role("admin", "volunteer")),
):
    result = await db.execute(
        select(Complaint).where(Complaint.reference_number == reference_number)
    )
    complaint = result.scalar_one_or_none()
    if not complaint:
        raise HTTPException(status_code=404, detail="Complaint not found")
    complaint.status = status_in
    if status_in == "closed":
        complaint.closed_at = datetime.now(timezone.utc)
    await db.commit()
    return {"reference_number": reference_number, "status": complaint.status}
