import asyncio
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
from app.core.rate_limit import check_rate_limit
from app.core.security import hash_password, verify_password
from app.db.session import get_db
from app.models.complaint import Complaint, ComplaintCategory, ComplaintUpdate
from app.models.portal import (
    AdminFactor,
    AdminSession,
    Alert,
    ExtraPhoto,
    Photo,
    SecurityEvent,
    SecurityPreference,
    VolunteerLetter,
    VolunteerRequest,
)
from app.models.rate_limit import RateLimit
from app.models.user import User
from app.services import admin_mfa as mfa
from app.services.complaint_report import render
from app.services.guard import alert_admin, audit, challenge, clean, record
from app.services.intake import CATEGORIES, STATES, limit, notify

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="app/templates")
COOKIE = "__Host-meru-mfa"
STAFF = {"case_reader": "Baca sahaja", "case_editor": "Urus aduan"}
PORTAL_ROLES = ("admin", *STAFF)
RETURN_ACCOUNTS = "__Host-meru-accounts"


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


async def origin(request: Request):
    if request.headers.get("origin") != "https://" + request.headers["host"]:
        raise HTTPException(403, "Permintaan tidak sah.")

    form = await request.form(max_files=6, max_fields=24)
    token = request.headers.get("x-csrf-token") or form.get("csrf", "")
    if not isinstance(token, str) or not compare_digest(
        token.encode(), request.state.csrf.encode()
    ):
        raise HTTPException(403, "Muat semula halaman sebelum menghantar.")


def digest(value):
    return sha256(value.encode()).hexdigest()


async def admin(request: Request, db=Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if token and db is not None:
        user = await db.scalar(
            select(User)
            .join(AdminSession)
            .where(
                AdminSession.digest == digest("mfa:" + token),
                AdminSession.expires > func.now(),
                AdminSession.last_seen > datetime.now(UTC) - timedelta(minutes=15),
                User.role.in_(PORTAL_ROLES),
                User.is_active.is_(True),
            )
        )
        if user:
            session = await db.get(AdminSession, digest("mfa:" + token))
            if not session:
                raise HTTPException(303, headers={"Location": "/admin/login"})
            session.last_seen = datetime.now(UTC)
            await db.commit()
            if user.role in STAFF:
                path = request.scope["route"].path
                allowed = path in {"/admin", "/admin/dashboard", "/admin/logout"} or (
                    path.startswith("/admin/aduan/")
                    and (request.method == "GET" or user.role == "case_editor")
                )
                if not allowed:
                    raise HTTPException(403, "Akses terhad kepada aduan.")
            return user
    if request.url.path == "/admin/akaun" and request.method == "GET":
        response = RedirectResponse("/admin/login", 303)
        response.set_cookie(
            RETURN_ACCOUNTS, "1", max_age=600, secure=True, httponly=True, samesite="lax"
        )
        raise HTTPException(
            303, headers={"Location": "/admin/login", "Set-Cookie": response.headers["set-cookie"]}
        )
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
    await limit(db, request, "login", 5, 900)
    await challenge(request)
    if not clean(email, 254):
        raise HTTPException(422)
    user = await db.scalar(
        select(User).where(
            User.email == email.strip().lower(),
            User.role.in_(PORTAL_ROLES),
            User.is_active.is_(True),
        )
    )
    if user and user.password_hash.startswith("invite:"):
        user = None
    if not user or not await run_in_threadpool(verify_password, password, user.password_hash):
        if not user:
            await run_in_threadpool(hash_password, password)
        failures = await db.scalar(
            select(func.count())
            .select_from(SecurityEvent)
            .where(
                SecurityEvent.action == "Log masuk gagal",
                SecurityEvent.created_at > datetime.now(UTC) - timedelta(minutes=15),
            )
        )
        await audit(db, "Log masuk gagal")
        await asyncio.sleep(min(2, 0.25 * (1 + failures)))
        return view(request, error="E-mel atau kata laluan tidak sah.")
    mfa.cipher()
    factor = await db.get(AdminFactor, user.id, with_for_update=True)
    if not factor or not (factor.activation_hash or factor.encrypted_seed):
        raise HTTPException(503, "Hubungi pengurus portal untuk pengaktifan 2FA.")
    factor.pending_seed = None
    response = pending_response(request, user, factor)
    await audit(db, "Menunggu pengesahan 2FA", user.id)
    return response


PENDING = "__Host-meru-2fa"


def binding(request, user, token):
    return digest(f"{token}:{request.state.csrf}:{user.password_hash}")


def pending_response(request, user, factor):
    token = token_urlsafe(40)
    factor.challenge_hash = binding(request, user, token)
    factor.challenge_expires = datetime.now(UTC) + timedelta(minutes=5)
    response = RedirectResponse("/admin/2fa", 303)
    response.set_cookie(
        PENDING, f"{user.id}.{token}", secure=True, httponly=True, samesite="strict", max_age=300
    )
    return response


async def pending_account(request, db, lock=False):
    invalid = HTTPException(303, headers={"Location": "/admin/login"})
    uid, _, token = request.cookies.get(PENDING, "").partition(".")
    if (
        db is None
        or not token
        or not (uid.isascii() and uid.isdigit() and len(uid) <= 10 and int(uid) <= 2147483647)
    ):
        raise invalid
    user = await db.get(User, int(uid), populate_existing=True)
    if not user or not user.is_active or user.role not in PORTAL_ROLES:
        raise invalid
    stmt = (
        select(AdminFactor)
        .where(
            AdminFactor.user_id == user.id,
            AdminFactor.challenge_hash == binding(request, user, token),
            AdminFactor.challenge_expires > func.now(),
        )
        .execution_options(populate_existing=True)
    )
    factor = await db.scalar(stmt.with_for_update() if lock else stmt)
    if not factor:
        raise invalid
    return user, factor


def factor_page(request, user, factor, error=None):
    if factor.pending_seed:
        seed = mfa.secret(user.id, factor.pending_seed)
        return view(
            request, mfa_stage="enrol", qr=mfa.qr_image(seed, user.email), seed=seed, error=error
        )
    return view(request, mfa_stage="verify" if factor.encrypted_seed else "activate", error=error)


@router.get("/2fa")
async def second_factor(request: Request, db=Depends(get_db)):
    user, factor = await pending_account(request, db)
    return factor_page(request, user, factor)


@router.post("/2fa", dependencies=[Depends(origin)])
async def verify_factor(request: Request, code: str = Form(..., max_length=96), db=Depends(get_db)):
    user, _ = await pending_account(request, db)
    # Count attempts per account, including across new password challenges.
    key = digest(f"otp-attempt:{user.id}")
    if not await check_rate_limit(db, key, 5, 900):
        await audit(db, "Disekat · 2FA", user.id)
        return view(request, mfa_stage="blocked")
    user, factor = await pending_account(request, db, lock=True)
    code = code.strip()
    activating = not factor.encrypted_seed
    if not factor.pending_seed:
        candidate = mfa.code_hash(code)
        recovery = (factor.recovery_hashes or "").split()
        initial = (
            activating
            and factor.activation_hash
            and compare_digest(candidate, factor.activation_hash)
        )
        replacing = not activating and any(compare_digest(candidate, h) for h in recovery)
        if initial or replacing:
            if replacing:
                recovery.remove(candidate)
                factor.recovery_hashes = " ".join(recovery)
            factor.pending_seed = mfa.new_seed(user.id)
            response = pending_response(request, user, factor)
            await audit(
                db, "Pendaftaran melalui kod pemulihan" if replacing else "Pendaftaran 2FA", user.id
            )
            return response

    enrolling = bool(factor.pending_seed)
    encrypted = factor.pending_seed or factor.encrypted_seed
    step = (
        mfa.valid_step(user.id, encrypted, code, None if enrolling else factor.last_step)
        if encrypted
        else None
    )
    if step is None:
        response = factor_page(
            request, user, factor, "Kod tidak sah atau telah digunakan. Semak kod dan cuba lagi."
        )
        await audit(db, "Pengesahan 2FA gagal", user.id)
        return response
    codes = None
    if enrolling:
        factor.encrypted_seed = factor.pending_seed
        factor.pending_seed = None
        factor.activation_hash = None
        codes = mfa.recovery_codes()
        factor.recovery_hashes = " ".join(mfa.code_hash(v) for v in codes)
        await db.execute(delete(AdminSession).where(AdminSession.user_id == user.id))
        record(db, "2FA diaktifkan", user.id)
    factor.last_step = step
    factor.challenge_hash = None
    factor.challenge_expires = None
    # A completed challenge clears its failed-attempt budget.
    await db.execute(delete(RateLimit).where(RateLimit.key == key))
    token = token_urlsafe(40)
    await db.execute(delete(AdminSession).where(AdminSession.expires <= func.now()))
    db.add(
        AdminSession(
            user_id=user.id,
            digest=digest("mfa:" + token),
            last_seen=datetime.now(UTC),
            expires=datetime.now(UTC) + timedelta(hours=8),
        )
    )
    await audit(db, "Log masuk", user.id)
    await alert_admin(db, "login")
    res = (
        view(request, mfa_stage="codes", codes=codes)
        if codes
        else RedirectResponse("/admin/dashboard", 303)
    )
    if not codes and user.role == "admin" and request.cookies.get(RETURN_ACCOUNTS) == "1":
        res = RedirectResponse("/admin/akaun", 303)
    res.delete_cookie(RETURN_ACCOUNTS, secure=True, httponly=True)
    res.delete_cookie(PENDING, secure=True, httponly=True, samesite="strict")
    res.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="lax", max_age=28800)
    return res


@router.post("/logout", dependencies=[Depends(origin)])
async def logout(request: Request, user=Depends(admin), db=Depends(get_db)):
    await db.execute(
        delete(AdminSession).where(AdminSession.digest == digest("mfa:" + request.cookies[COOKIE]))
    )
    await audit(db, "Log keluar", user.id)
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
    if (q and not clean(q, 100)) or (state and state not in STATES):
        raise HTTPException(422)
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
    letters = {}
    if items:
        rows = await db.execute(
            select(VolunteerLetter.request_id, VolunteerLetter.position)
            .where(VolunteerLetter.request_id.in_([v.id for v in items]))
            .order_by(VolunteerLetter.position)
        )
        for vid, slot in rows:
            letters.setdefault(vid, []).append(slot)
    await audit(db, "Lihat sukarelawan", user.id)
    return view(request, user=user, items=items, letters=letters)


@router.get("/sukarelawan/{vid}/surat/{slot}")
async def volunteer_letter(vid: int, slot: int, user=Depends(admin), db=Depends(get_db)):
    if not (1 <= slot <= 4 and 1 <= vid <= 2147483647):
        raise HTTPException(404)
    letter = await db.get(VolunteerLetter, (vid, slot))
    if not letter:
        raise HTTPException(404)
    data = letter.data
    await audit(db, "Lihat surat KRT", user.id, vid)
    return Response(
        data,
        media_type="image/jpeg",
        headers={
            "Content-Disposition": f'inline; filename="surat-krt-{slot}.jpg"',
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )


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
async def case_pdf(
    request: Request,
    cid: int,
    kongsi: bool = False,
    ringkas: bool = False,
    user=Depends(admin),
    db=Depends(get_db),
):
    await limit(db, request, "pdf", 30)
    c, history, alert = await case_record(db, cid)
    first = await db.scalar(select(Photo.data).where(Photo.complaint_id == cid))
    photos = [first] if first else []
    photos.extend(
        await db.scalars(
            select(ExtraPhoto.data)
            .where(ExtraPhoto.complaint_id == cid)
            .order_by(ExtraPhoto.position)
        )
    )
    suffix = "-Ringkas" if ringkas else ""
    filename = f"Aduan-{c.reference_number}{suffix}.pdf"
    body = await run_in_threadpool(render, c, history, alert, photos, ringkas)
    await audit(
        db,
        ("Permintaan kongsi PDF" if kongsi else "Jana PDF") + (" ringkas" if ringkas else " penuh"),
        user.id,
        cid,
    )
    return Response(
        body,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/aduan/{cid}")
async def detail(cid: int, request: Request, user=Depends(admin), db=Depends(get_db)):
    c, history, alert = await case_record(db, cid)
    positions = [1] if await db.scalar(select(exists().where(Photo.complaint_id == cid))) else []
    positions.extend(
        await db.scalars(
            select(ExtraPhoto.position)
            .where(ExtraPhoto.complaint_id == cid)
            .order_by(ExtraPhoto.position)
        )
    )
    await audit(db, "Lihat aduan", user.id, cid)
    return view(
        request,
        user=user,
        c=c,
        history=history,
        alert=alert,
        positions=positions,
    )


@router.get("/aduan/{cid}/foto")
async def image(cid: int, slot: int = 1, user=Depends(admin), db=Depends(get_db)):
    if slot not in range(1, 5):
        raise HTTPException(404)
    photo = await db.get(Photo, cid) if slot == 1 else await db.get(ExtraPhoto, (cid, slot))
    if not photo:
        raise HTTPException(404)
    await audit(db, "Lihat gambar", user.id, cid)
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
    if not c or state not in STATES or (note and not clean(note, 2000)):
        raise HTTPException(422)
    if c.status != state:
        c.closed_at = datetime.now(UTC) if state in ("closed", "rejected") else None
    desc = f"{STATES.get(c.status, c.status)} → {STATES[state]} · {note.strip()}"
    c.status = state
    db.add(ComplaintUpdate(complaint_id=cid, user_id=user.id, note=desc, public_update=False))
    await audit(db, "Kemas kini aduan", user.id, cid)
    return RedirectResponse(f"/admin/aduan/{cid}", 303)


@router.post("/aduan/{cid}/retry", dependencies=[Depends(origin)])
async def retry(request: Request, cid: int, user=Depends(admin), db=Depends(get_db)):
    await limit(db, request, "retry", 10)
    await audit(db, "Cuba semula e-mel", user.id, cid)
    await notify(db, cid)
    return RedirectResponse(f"/admin/aduan/{cid}", 303)


@router.get("/setup")
async def setup(request: Request, db=Depends(get_db)):
    if (
        settings.MERU_RUNTIME_URL
        or settings.VERCEL
        or not settings.ADMIN_EMAIL
        or len(settings.ADMIN_SETUP_KEY) < 32
    ):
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
    if settings.MERU_RUNTIME_URL or settings.VERCEL:
        raise HTTPException(404)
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
    await db.flush()
    uid = await db.scalar(select(User.id).where(User.email == settings.ADMIN_EMAIL.lower()))
    db.add(AdminFactor(user_id=uid, activation_hash=mfa.code_hash(key)))
    await db.commit()
    return RedirectResponse("/admin/login", 303)


@router.get("/security")
async def centre(request: Request, page: int = 1, user=Depends(admin), db=Depends(get_db)):
    now = datetime.now(UTC)
    page = min(max(1, page), 1000)
    sessions = await db.scalars(
        select(AdminSession)
        .where(
            AdminSession.user_id == user.id,
            AdminSession.expires > now,
            AdminSession.last_seen > now - timedelta(minutes=15),
        )
        .order_by(AdminSession.last_seen.desc())
    )
    active = [
        (
            digest(row.digest)[:24],
            row.last_seen,
            row.expires,
            row.digest == digest("mfa:" + request.cookies[COOKIE]),
        )
        for row in sessions
    ]
    events = (
        await db.scalars(
            select(SecurityEvent)
            .order_by(SecurityEvent.id.desc())
            .offset((page - 1) * 50)
            .limit(51)
        )
    ).all()
    totals = dict(
        (
            await db.execute(
                select(SecurityEvent.action, func.count())
                .where(SecurityEvent.created_at >= now - timedelta(hours=24))
                .group_by(SecurityEvent.action)
            )
        ).all()
    )
    pref = await db.get(SecurityPreference, 1)
    return view(
        request,
        user=user,
        security=True,
        recovery_left=len((await db.get(AdminFactor, user.id)).recovery_hashes.split()),
        active=active,
        events=events[:50],
        page=page,
        more=len(events) > 50,
        totals=totals,
        blocked=sum(n for a, n in totals.items() if a.startswith("Disekat")),
        alerts=pref and pref.alerts,
    )


@router.post("/security/revoke", dependencies=[Depends(origin)])
async def revoke(sid: str = Form(..., max_length=24), user=Depends(admin), db=Depends(get_db)):
    for row in await db.scalars(select(AdminSession).where(AdminSession.user_id == user.id)):
        if digest(row.digest)[:24] == sid:
            await db.delete(row)
            await audit(db, "Tamatkan sesi", user.id)
            await alert_admin(db, "revoked")
            break
    return RedirectResponse("/admin/security", 303)


@router.post("/security/alerts", dependencies=[Depends(origin)])
async def preferences(enabled: bool = Form(False), user=Depends(admin), db=Depends(get_db)):
    await db.merge(SecurityPreference(id=1, alerts=enabled))
    await audit(db, "Amaran diaktifkan" if enabled else "Amaran dimatikan", user.id)
    if enabled:
        await alert_admin(db, "enabled")
    return RedirectResponse("/admin/security", 303)
