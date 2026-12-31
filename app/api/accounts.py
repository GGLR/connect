"""Direct-link staff management. No public sign-up or navigation entry."""

import secrets

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.api.admin import COOKIE, STAFF, admin, digest, origin, pending_response, view
from app.core.security import hash_password
from app.db.session import get_db
from app.models.portal import AdminFactor, SecurityEvent
from app.models.user import User
from app.services import admin_mfa as mfa
from app.services.guard import audit, challenge
from app.services.intake import limit


async def require_enrollment_open():
    # Enrollment is closed for all callers, including signed-in owners.
    raise HTTPException(status_code=404)


router = APIRouter(prefix="/admin", dependencies=[Depends(require_enrollment_open)])
LABELS = {
    "invite": "Jemput admin",
    "renew": "Jana semula jemputan",
    "access": "Tukar akses",
    "enable": "Aktifkan semula admin",
    "disable": "Nyahaktifkan admin",
}


async def owner(user=Depends(admin)):
    # Only the original, provisioned admin has this role.
    if user.role != "admin":
        raise HTTPException(403)
    return user


async def panel(request, db, user, selected=0, **context):
    staff = (
        await db.scalars(select(User).where(User.role.in_(STAFF)).order_by(User.id.desc()))
    ).all()
    enrolled = set(
        await db.scalars(select(AdminFactor.user_id).where(AdminFactor.encrypted_seed.is_not(None)))
    )
    account = next((u for u in staff if u.id == selected), None)
    events = []
    if account:
        events = (
            await db.scalars(
                select(SecurityEvent)
                .where(
                    (SecurityEvent.actor == account.id)
                    | (
                        (SecurityEvent.subject == account.id)
                        & SecurityEvent.action.in_(LABELS.values())
                    )
                )
                .order_by(SecurityEvent.id.desc())
                .limit(50)
            )
        ).all()
    return view(
        request,
        user=user,
        accounts_page="manage",
        staff=staff,
        enrolled=enrolled,
        roles=STAFF,
        account=account,
        events=events,
        **context,
    )


@router.get("/akaun")
async def accounts(request: Request, history: int = 0, user=Depends(owner), db=Depends(get_db)):
    return await panel(request, db, user, history)


@router.post("/akaun", dependencies=[Depends(origin)])
async def manage(
    request: Request,
    action: str = Form(...),
    target: int = Form(0, ge=0, le=2147483647),
    email: str = Form("", max_length=254),
    access: str = Form(""),
    user=Depends(owner),
    db=Depends(get_db),
):
    await limit(db, request, "manage-staff", 30, 900)
    if action not in LABELS or (action in ("access", "invite") and access not in STAFF):
        raise HTTPException(422, "Pilihan tidak sah.")
    if action == "invite":
        try:
            email = validate_email(
                email.strip(), check_deliverability=False, allow_smtputf8=False
            ).normalized.lower()
        except EmailNotValidError:
            return await panel(request, db, user, error="Semak alamat e-mel.")
    code = secrets.token_hex(16).upper() if action in ("invite", "renew") else ""
    uid = await db.scalar(
        select(
            func.meru_manage_staff(
                digest("mfa:" + request.cookies[COOKIE]),
                action,
                target,
                email,
                access,
                mfa.code_hash(code),
            )
        )
    )
    if not uid:
        return await panel(
            request,
            db,
            user,
            error="E-mel sudah digunakan atau tindakan tidak tersedia. Semak akaun.",
        )
    await audit(db, LABELS[action], user.id, uid)
    if code:
        return await panel(request, db, user, uid, code=code)
    return RedirectResponse(f"/admin/akaun?history={uid}", 303)


@router.get("/aktif")
async def activate_form(request: Request):
    return view(request, accounts_page="activate")


@router.post("/aktif", dependencies=[Depends(origin)])
async def activate(
    request: Request,
    email: str = Form(..., max_length=254),
    code: str = Form(..., max_length=96),
    password: str = Form(..., min_length=14, max_length=256),
    db=Depends(get_db),
):
    await limit(db, request, "staff-activation", 5, 900)
    await challenge(request)
    if len(password.strip()) < 14:
        return view(
            request,
            accounts_page="activate",
            error="Gunakan sekurang-kurangnya 14 aksara untuk kata laluan.",
        )
    key = mfa.code_hash(code)
    user = await db.scalar(
        select(User).where(
            User.email == email.strip().lower(), User.role.in_(STAFF), User.is_active.is_(True)
        )
    )
    if user and secrets.compare_digest(user.password_hash, "invite:" + key):
        hashed = await run_in_threadpool(hash_password, password)
        uid = await db.scalar(select(func.meru_accept_staff(user.id, key, hashed)))
        if uid:
            await db.refresh(user)
            factor = await db.get(AdminFactor, user.id, with_for_update=True)
            if not factor:
                raise HTTPException(503)
            factor.pending_seed = mfa.new_seed(uid)
            response = pending_response(request, user, factor)
            await audit(db, "Pendaftaran 2FA", uid)
            return response
    return view(
        request,
        accounts_page="activate",
        error="Jemputan tidak sah, sudah digunakan atau tamat tempoh.",
    )
