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


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})


@router.get("/aduan/baru", response_class=HTMLResponse)
async def complaint_form(request: Request, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(ComplaintCategory).where(ComplaintCategory.is_active == True)  # noqa: E712
    )
    categories = result.scalars().all()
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

    cat_result = await db.execute(
        select(ComplaintCategory).where(ComplaintCategory.name == category)
    )
    cat = cat_result.scalar_one_or_none()

    complaint = Complaint(
        reference_number="MERU" + uuid.uuid4().hex[:8].upper(),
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
    await db.refresh(complaint)

    return RedirectResponse(
        url=f"/aduan/terima?ref={complaint.reference_number}", status_code=303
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
        result = await db.execute(
            select(Complaint).where(
                Complaint.reference_number == ref,
                Complaint.phone == phone,
            )
        )
        complaint = result.scalar_one_or_none()

    return templates.TemplateResponse(
        "complaint_status.html",
        {
            "request": request,
            "complaint": complaint,
            "ref_submitted": ref_submitted,
        },
    )
