from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, exists, func, select
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.db.session import get_db
from app.models.complaint import Complaint, ComplaintCategory, ComplaintUpdate
from app.models.portal import AdminSession, Alert, Photo, VolunteerRequest
from app.models.user import User
from app.services.complaint_report import render
from app.services.intake import CATEGORIES, STATES, limit, notify

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="app/templates")
COOKIE = "__Host-meru"


def stamp(dt):
    return (
        dt.replace(tzinfo=dt.tzinfo or UTC)
        .astimezone(ZoneInfo("Asia/Kuala_Lumpur"))
        .strftime("%d/%m/%Y · %H:%M")
    )


templates.env.filters["mytime"] = stamp


def view(request, **values):
    return templates.TemplateResponse(
        request=request,
        name="portal.html",
        context=dict(states=STATES, categories=CATEGORIES, **values),
    )


def origin(request: Request):
    if request.headers.get("origin") != "https://" + request.headers["host"]:
        raise HTTPException(403, "Permintaan tidak sah.")


def digest(value):
    return sha256(value.encode()).hexdigest()


async def admin(request: Request, db=Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if token and db is not None:
        user = await db.scalar(
            select(User)
            .join(AdminSession)
            .where(
                AdminSession.digest == digest(token),
                AdminSession.expires > func.now(),
                User.role == "admin",
                User.is_active.is_(True),
            )
        )
        if user:
            return user
    raise HTTPException(303, headers={"Location": "/admin/login"})


@router.get("/login")
async def login(request: Request):
    return view(request)


@router.post("/login", dependencies=[Depends(origin)])
async def signin(
    request: Request,
    email: str = Form(..., max_length=254),
    password: str = Form(..., max_length=256),
    db=Depends(get_db),
):
    await limit(db, request, "login", 8, 900)
    user = await db.scalar(
        select(User).where(
            User.email == email.strip().lower(), User.role == "admin", User.is_active.is_(True)
        )
    )
    if not user or not await run_in_threadpool(verify_password, password, user.password_hash):
        return view(request, error="E-mel atau kata laluan tidak sah.")
    token = token_urlsafe(40)
    await db.execute(delete(AdminSession).where(AdminSession.expires <= func.now()))
    db.add(
        AdminSession(
            user_id=user.id, digest=digest(token), expires=datetime.now(UTC) + timedelta(minutes=30)
        )
    )
    await db.commit()
    res = RedirectResponse("/admin/dashboard", 303)
    res.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="lax", max_age=1800)
    return res


@router.post("/logout", dependencies=[Depends(origin)])
async def logout(request: Request, user=Depends(admin), db=Depends(get_db)):
    await db.execute(
        delete(AdminSession).where(AdminSession.digest == digest(request.cookies[COOKIE]))
    )
    await db.commit()
    res = RedirectResponse("/admin/login", 303)
    res.delete_cookie(COOKIE, secure=True, httponly=True)
    return res


@router.get("")
@router.get("/dashboard")
async def dashboard(
    request: Request,
    q: str = "",
    state: str = "",
    page: int = 1,
    user=Depends(admin),
    db=Depends(get_db),
):
    page = max(1, min(page, 99999))
    counts = dict(
        (await db.execute(select(Complaint.status, func.count()).group_by(Complaint.status))).all()
    )
    query = (
        select(Complaint, ComplaintCategory.name, Alert.state)
        .outerjoin(ComplaintCategory)
        .outerjoin(Alert, Complaint.id == Alert.complaint_id)
    )
    if state in STATES:
        query = query.where(Complaint.status == state)
    if q.strip():
        query = query.where(
            Complaint.reference_number.contains(q.strip().upper(), autoescape=True)
            | Complaint.location.icontains(q.strip(), autoescape=True)
        )
    rows = (
        await db.execute(query.order_by(Complaint.id.desc()).offset((page - 1) * 25).limit(26))
    ).all()
    return view(
        request,
        user=user,
        counts=counts,
        rows=rows[:25],
        more=len(rows) > 25,
        page=page,
        q=q,
        state=state,
    )


@router.get("/sukarelawan")
async def volunteers(request: Request, user=Depends(admin), db=Depends(get_db)):
    items = (
        await db.scalars(select(VolunteerRequest).order_by(VolunteerRequest.id.desc()).limit(100))
    ).all()
    return view(request, user=user, items=items)


async def case_record(db, cid):
    c = await db.scalar(
        select(Complaint).options(selectinload(Complaint.category)).where(Complaint.id == cid)
    )
    if not c:
        raise HTTPException(404)
    history = (
        await db.execute(
            select(ComplaintUpdate, User.email)
            .outerjoin(User)
            .where(ComplaintUpdate.complaint_id == cid)
            .order_by(ComplaintUpdate.id.desc())
        )
    ).all()
    return c, history, await db.get(Alert, cid)


@router.get("/aduan/{cid}/pdf")
async def case_pdf(cid: int, ringkas: bool = False, user=Depends(admin), db=Depends(get_db)):
    c, history, alert = await case_record(db, cid)
    photo = await db.scalar(select(Photo.data).where(Photo.complaint_id == cid))
    suffix = "-Ringkas" if ringkas else ""
    filename = f"Aduan-{c.reference_number}{suffix}.pdf"
    body = await run_in_threadpool(render, c, history, alert, photo, ringkas)
    return Response(
        body,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/aduan/{cid}")
async def detail(cid: int, request: Request, user=Depends(admin), db=Depends(get_db)):
    c, history, alert = await case_record(db, cid)
    return view(
        request,
        user=user,
        c=c,
        history=history,
        alert=alert,
        photo=await db.scalar(select(exists().where(Photo.complaint_id == cid))),
    )


@router.get("/aduan/{cid}/foto")
async def image(cid: int, user=Depends(admin), db=Depends(get_db)):
    photo = await db.get(Photo, cid)
    if not photo:
        raise HTTPException(404)
    return Response(photo.data, media_type="image/jpeg")


@router.post("/aduan/{cid}", dependencies=[Depends(origin)])
async def change(
    cid: int,
    state: str = Form(...),
    note: str = Form("", max_length=2000),
    user=Depends(admin),
    db=Depends(get_db),
):
    c = await db.get(Complaint, cid, with_for_update=True)
    if not c or state not in STATES:
        raise HTTPException(422)
    if c.status != state:
        c.closed_at = datetime.now(UTC) if state in ("closed", "rejected") else None
    desc = f"{STATES.get(c.status,c.status)} → {STATES[state]} · {note.strip()}"
    c.status = state
    db.add(ComplaintUpdate(complaint_id=cid, user_id=user.id, note=desc, public_update=False))
    await db.commit()
    return RedirectResponse(f"/admin/aduan/{cid}", 303)


@router.post("/aduan/{cid}/retry", dependencies=[Depends(origin)])
async def retry(cid: int, user=Depends(admin), db=Depends(get_db)):
    await notify(db, cid)
    return RedirectResponse(f"/admin/aduan/{cid}", 303)


@router.get("/setup")
async def setup(request: Request, db=Depends(get_db)):
    if not settings.ADMIN_EMAIL or len(settings.ADMIN_SETUP_KEY) < 32:
        raise HTTPException(404)
    if db is None:
        raise HTTPException(503, "Pangkalan data belum tersedia.")
    if await db.scalar(select(User.id).where(User.role == "admin").limit(1)):
        return RedirectResponse("/admin/login", 303)
    return view(request, setup=True)


@router.post("/setup", dependencies=[Depends(origin)])
async def activate(
    request: Request,
    email: str = Form(...),
    key: str = Form(...),
    password: str = Form(..., min_length=14, max_length=256),
    db=Depends(get_db),
):
    await limit(db, request, "setup", 5, 900)
    if (
        not settings.ADMIN_EMAIL
        or email.strip().lower() != settings.ADMIN_EMAIL.lower()
        or len(settings.ADMIN_SETUP_KEY) < 32
        or not compare_digest(key.encode(), settings.ADMIN_SETUP_KEY.encode())
    ):
        raise HTTPException(403, "Maklumat pengaktifan tidak sah.")
    if await db.scalar(select(User.id).where(User.role == "admin").limit(1)):
        raise HTTPException(409, "Akaun pentadbir sudah diaktifkan.")
    db.add(
        User(
            email=settings.ADMIN_EMAIL.lower(),
            role="admin",
            password_hash=await run_in_threadpool(hash_password, password),
        )
    )
    await db.commit()
    return RedirectResponse("/admin/login", 303)
