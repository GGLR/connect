import re
import secrets
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.complaint import Complaint, ComplaintCategory
from app.services.guard import challenge, clean
from app.services.intake import CATEGORIES, STATES, limit, normalize, save, save_volunteer
from app.services.receipt import receipt_pdf

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(request, "home.html", {"request": request})


@router.get("/aduan/baru", response_class=HTMLResponse)
async def complaint_form(request: Request, db: AsyncSession = Depends(get_db)):
    if db is None:
        raise HTTPException(503, "Borang aduan belum tersedia.")
    names = await db.scalars(
        select(ComplaintCategory.name)
        .where(ComplaintCategory.is_active.is_(True))
        .order_by(ComplaintCategory.id)
    )
    categories = {key: CATEGORIES[key] for key in names if key in CATEGORIES}
    if not categories:
        raise HTTPException(503, "Tiada kategori aktif.")
    return templates.TemplateResponse(
        request=request,
        name="complaint_form.html",
        context={"categories": categories, "submission_key": secrets.token_hex(32)},
    )


@router.post("/aduan/baru")
async def submit_complaint_html(
    request: Request,
    submission_key: str = Form(..., pattern=r"^[a-f0-9]{64}$"),
    photo: list[UploadFile] | None = None,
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

    await challenge(request)
    c = await save(
        db,
        request,
        category,
        location,
        description,
        name,
        phone,
        consent == "true",
        photos=photo,
        submission_key=submission_key,
    )
    ref = c.reference_number
    if request.headers.get("accept") == "application/json":
        return JSONResponse({"reference": ref})
    return RedirectResponse(url=f"/aduan/terima?ref={ref}", status_code=303)


@router.get("/aduan/terima", response_class=HTMLResponse)
async def complaint_success(request: Request, ref: str = "", db=Depends(get_db)):
    if not re.fullmatch(r"MERU[A-F0-9]{24}", ref):
        return RedirectResponse("/aduan/status", 303)
    if db is None:
        raise HTTPException(503, "Sila semak status aduan sebentar lagi.")
    created = await db.scalar(select(Complaint.created_at).where(Complaint.reference_number == ref))
    if created is None:
        return RedirectResponse("/aduan/status", 303)
    return templates.TemplateResponse(
        request,
        "complaint_success.html",
        {"request": request, "reference_number": ref, "pdf": receipt_pdf(ref, created)},
    )


@router.get("/aduan/status")
async def lookup(request: Request, ref: str = ""):
    return templates.TemplateResponse(
        request, "complaint_status.html", dict(request=request, ref=ref)
    )


@router.post("/aduan/status")
async def status(
    request: Request, ref: str = Form(...), phone: str = Form(...), db=Depends(get_db)
):
    await limit(db, request, "status", 20)
    await challenge(request)
    if not clean(ref, 64) or not clean(phone, 32):
        raise HTTPException(422, "Semak rujukan dan telefon.")
    c = await db.scalar(
        select(Complaint).where(
            Complaint.reference_number == ref.strip().upper(), Complaint.phone == normalize(phone)
        )
    )
    item = (
        dict(reference_number=c.reference_number, status=STATES.get(c.status, c.status))
        if c
        else None
    )
    return templates.TemplateResponse(
        request,
        "complaint_status.html",
        dict(request=request, ref=ref, complaint=item, ref_submitted=True),
    )


@router.get("/sukarelawan/permohonan", response_class=HTMLResponse)
async def volunteer_form(request: Request):
    return templates.TemplateResponse(
        request,
        "volunteer_form.html",
        {"request": request, "submission_key": secrets.token_hex(32)},
    )


@router.post("/sukarelawan/permohonan")
async def submit_volunteer_html(
    request: Request,
    submission_key: str = Form(..., pattern=r"^[a-f0-9]{64}$"),
    photo: list[UploadFile] | None = None,
    name: str = Form(...),
    phone: str = Form(...),
    location: str = Form(...),
    db: AsyncSession = Depends(get_db),
    activity_type: str = Form(...),
    activity_date: str = Form(...),
    volunteers_needed: str = Form(...),
    description: str = Form(...),
    consent: str = Form("false"),
    honeypot: str = Form(""),
):
    if honeypot:
        return RedirectResponse(url="/", status_code=303)

    if db is None:
        raise HTTPException(503, "Pangkalan data belum tersedia.")
    await challenge(request)
    phone = normalize(phone)
    try:
        activity_date = date.fromisoformat(activity_date).isoformat()
        if not 1 <= int(volunteers_needed) <= 50 or not re.fullmatch(
            "[0-9]{1,2}", volunteers_needed
        ):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Semak tarikh dan bilangan sukarelawan.")
    if (
        activity_type not in ("gotong_royong", "bersih_kawasan", "baiki_kemudahan", "lain_lain")
        or not re.fullmatch(r"[+]?[0-9]{8,15}", phone)
        or not all(clean(v, n) for v, n in [(name, 150), (location, 255), (description, 5000)])
    ):
        raise HTTPException(422, "Semak butiran permohonan.")
    if consent != "true":
        raise HTTPException(422, "Persetujuan diperlukan.")
    await save_volunteer(
        db,
        request,
        submission_key,
        {
            "name": name,
            "phone": phone,
            "location": location,
            "activity_type": activity_type,
            "activity_date": activity_date,
            "volunteers_needed": volunteers_needed,
            "description": description,
            "consent": consent == "true",
        },
        photo,
    )
    if request.headers.get("accept") == "application/json":
        return JSONResponse({"accepted": True})
    return RedirectResponse(url="/", status_code=303)
