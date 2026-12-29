from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.complaint import Complaint, ComplaintCategory
from app.models.portal import VolunteerRequest
from app.services.intake import CATEGORIES, STATES, limit, normalize, save

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})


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
        request=request, name="complaint_form.html", context={"categories": categories}
    )


@router.post("/aduan/baru")
async def submit_complaint_html(
    request: Request,
    photo: UploadFile | None = None,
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

    c = await save(
        db, request, category, location, description, name, phone, consent == "true", photo
    )
    ref = c.reference_number
    return RedirectResponse(url=f"/aduan/terima?ref={ref}", status_code=303)


@router.get("/aduan/terima", response_class=HTMLResponse)
async def complaint_success(request: Request, ref: str = ""):
    return templates.TemplateResponse(
        "complaint_success.html",
        {"request": request, "reference_number": ref},
    )


@router.get("/aduan/status")
async def lookup(request: Request, ref: str = ""):
    return templates.TemplateResponse("complaint_status.html", dict(request=request, ref=ref))


@router.post("/aduan/status")
async def status(
    request: Request, ref: str = Form(...), phone: str = Form(...), db=Depends(get_db)
):
    await limit(db, request, "status", 25)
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
        "complaint_status.html", dict(request=request, ref=ref, complaint=item, ref_submitted=True)
    )


# Dummy activity posts per month for the Aktiviti page
_ACTIVITY_DESCRIPTIONS = [
    "Bersihkan longkang di Taman Meru Indah",
    "Potong pokok di taman rekreasi Meru",
    "Baiki paip bawah jalan bocor di Jalan Meru",
    "Aduan ke KDEB masalah logistik",
    "Baiki padang di lapangan komuniti",
    "Bersihkan longkang di Taman Meru Murni",
    "Potong pokok di tepi jalanraya",
    "Baiki paip bocor di taman perumahan",
    "Aduan ke KDEB bekalan air",
    "Baiki padang dan peralatan taman",
]

_months_ms = {
    1: "Januari",
    2: "Februari",
    3: "Mac",
    4: "April",
    5: "Mei",
    6: "Jun",
    7: "Julai",
    8: "Ogos",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Disember",
}


def _dummy_activities() -> dict[str, list[dict]]:
    activities: dict[str, list[dict]] = {}
    for year in (2027, 2028, 2029):
        for month in range(1, 13):
            key = f"{_months_ms[month]} {year}"
            posts: list[dict] = []
            for i in range(10):
                desc = _ACTIVITY_DESCRIPTIONS[i % len(_ACTIVITY_DESCRIPTIONS)]
                posts.append(
                    {
                        "id": f"{year}-{month:02d}-{i+1:02d}",
                        "month": key,
                        "title": desc,
                        "status": "Selesai" if i % 3 != 0 else "Diproses",
                        "area": [
                            "Taman Meru Indah",
                            "Taman Meru Murni",
                            "Meru Raya",
                            "Bandar Meru",
                        ][i % 4],
                        "date": f"{i+1:02d}/{month:02d}/{year}",
                    }
                )
            activities[key] = posts
    return activities


_memory_activities = _dummy_activities()


# Dashboard KPI snapshot (real values when DB configured; dummy otherwise)
_DASHBOARD = {
    "programmes": 48,
    "active_volunteers": 50,
    "complaints_assisted": 200,
    "complaint_resolution_pct": 60,
    "satisfaction_pct": 75,
    "partner_orgs": 10,
    "businesses": 30,
    "csr_rm": 15000,
    "financial_reports": 12,
}


def _monthly_progress() -> list[dict]:
    labels = []
    completed = []
    pending = []
    for year in (2027, 2028, 2029):
        for month in range(1, 13):
            key = f"{_months_ms[month]} {year}"
            posts = _memory_activities.get(key, [])
            done = sum(1 for p in posts if p["status"] == "Selesai")
            labels.append(key)
            completed.append(done)
            pending.append(len(posts) - done)
    return {"labels": labels, "completed": completed, "pending": pending}


_memory_dashboard = _DASHBOARD
_memory_chart = _monthly_progress()


@router.get("/sukarelawan/permohonan", response_class=HTMLResponse)
async def volunteer_form(request: Request):
    return templates.TemplateResponse("volunteer_form.html", {"request": request})


@router.post("/sukarelawan/permohonan")
async def submit_volunteer_html(
    request: Request,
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

    await limit(db, request, "volunteer", 8, 3600)
    if consent != "true":
        raise HTTPException(422, "Persetujuan diperlukan.")
    db.add(
        VolunteerRequest(
            **{
                "name": name,
                "phone": phone,
                "location": location,
                "activity_type": activity_type,
                "activity_date": activity_date,
                "volunteers_needed": volunteers_needed,
                "description": description,
                "consent": consent == "true",
            }
        )
    )
    await db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.get("/aktiviti", response_class=HTMLResponse)
async def aktiviti(request: Request):
    return templates.TemplateResponse(
        "aktiviti.html",
        {
            "request": request,
            "activities": _memory_activities,
            "dashboard": _memory_dashboard,
            "chart": _memory_chart,
        },
    )
