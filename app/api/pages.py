import uuid

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.complaint import Complaint, ComplaintCategory

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

# In-memory fallback store when DATABASE_URL is not configured
_memory_complaints: list[dict] = []
_memory_categories = [
    {"id": 1, "name": "drainage", "is_active": True},
    {"id": 2, "name": "streetlight", "is_active": True},
    {"id": 3, "name": "pothole", "is_active": True},
    {"id": 4, "name": "flood", "is_active": True},
    {"id": 5, "name": "other", "is_active": True},
]


def _memory_find(ref: str, phone: str) -> dict | None:
    for c in _memory_complaints:
        if c["reference_number"] == ref and c["phone"] == phone:
            return c
    return None


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})


@router.get("/aduan/baru", response_class=HTMLResponse)
async def complaint_form(request: Request, db: AsyncSession = Depends(get_db)):
    categories = _memory_categories
    if db is not None:
        try:
            result = await db.execute(
                select(ComplaintCategory).where(ComplaintCategory.is_active == True)  # noqa: E712
            )
            categories = [
                {"id": c.id, "name": c.name, "is_active": c.is_active}
                for c in result.scalars().all()
            ] or _memory_categories
        except Exception:
            pass
    return templates.TemplateResponse(
        "complaint_form.html", {"request": request, "categories": categories}
    )


@router.post("/aduan/baru")
async def submit_complaint_html(
    request: Request,
    category: str = Form(...),
    location: str = Form(...),
    description: str = Form(...),
    name: str = Form(...),
    phone: str = Form(...),
    consent: str = Form("false"),
    honeypot: str = Form(""),
    db: AsyncSession = Depends(get_db),
):
    if honeypot:
        return RedirectResponse(url="/", status_code=303)

    ref = "MERU" + uuid.uuid4().hex[:8].upper()
    complaint_data = {
        "reference_number": ref,
        "category": category,
        "location": location,
        "description": description,
        "name": name,
        "phone": phone,
        "consent": consent == "true",
        "status": "new",
        "public_updates": [],
    }

    if db is not None:
        try:
            cat_result = await db.execute(
                select(ComplaintCategory).where(ComplaintCategory.name == category)
            )
            cat = cat_result.scalar_one_or_none()

            complaint = Complaint(
                reference_number=ref,
                category_id=cat.id if cat else None,
                location=location,
                description=description,
                name=name,
                phone=phone,
                consent=(consent == "true"),
                status="new",
            )
            db.add(complaint)
            await db.commit()
        except Exception:
            _memory_complaints.append(complaint_data)
    else:
        _memory_complaints.append(complaint_data)

    return RedirectResponse(
        url=f"/aduan/terima?ref={ref}", status_code=303
    )


@router.get("/aduan/terima", response_class=HTMLResponse)
async def complaint_success(request: Request, ref: str = ""):
    return templates.TemplateResponse(
        "complaint_success.html",
        {"request": request, "reference_number": ref},
    )


@router.get("/aduan/status", response_class=HTMLResponse)
async def complaint_status(
    request: Request,
    ref: str = "",
    phone: str = "",
    db: AsyncSession = Depends(get_db),
):
    complaint = None
    ref_submitted = bool(ref)

    if ref and phone:
        if db is not None:
            try:
                result = await db.execute(
                    select(Complaint).where(
                        Complaint.reference_number == ref,
                        Complaint.phone == phone,
                    )
                )
                complaint = result.scalar_one_or_none()
                if complaint is not None:
                    complaint = {
                        "reference_number": complaint.reference_number,
                        "status": complaint.status,
                        "location": complaint.location,
                        "description": complaint.description,
                        "created_at": str(complaint.created_at),
                        "public_updates": [],
                    }
            except Exception:
                complaint = None
        if complaint is None:
            complaint = _memory_find(ref, phone)

    return templates.TemplateResponse(
        "complaint_status.html",
        {
            "request": request,
            "complaint": complaint,
            "ref_submitted": ref_submitted,
        },
    )
