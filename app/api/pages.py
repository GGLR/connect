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
    1: "Januari", 2: "Februari", 3: "Mac", 4: "April",
    5: "Mei", 6: "Jun", 7: "Julai", 8: "Ogos",
    9: "September", 10: "Oktober", 11: "November", 12: "Disember",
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


# In-memory volunteer applications store
_memory_volunteers: list[dict] = []


@router.get("/sukarelawan/permohonan", response_class=HTMLResponse)
async def volunteer_form(request: Request):
    return templates.TemplateResponse(
        "volunteer_form.html", {"request": request}
    )


@router.post("/sukarelawan/permohonan")
async def submit_volunteer_html(
    request: Request,
    name: str = Form(...),
    phone: str = Form(...),
    location: str = Form(...),
    activity_type: str = Form(...),
    activity_date: str = Form(...),
    volunteers_needed: str = Form(...),
    description: str = Form(...),
    consent: str = Form("false"),
    honeypot: str = Form(""),
):
    if honeypot:
        return RedirectResponse(url="/", status_code=303)

    _memory_volunteers.append({
        "name": name,
        "phone": phone,
        "location": location,
        "activity_type": activity_type,
        "activity_date": activity_date,
        "volunteers_needed": volunteers_needed,
        "description": description,
        "consent": consent == "true",
    })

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
