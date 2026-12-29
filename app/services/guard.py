import hashlib
import re

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.core.rate_limit import check_rate_limit
from app.models.portal import SecurityEvent, SecurityPreference
from app.services.turnstile import verify_turnstile


def clean(s, n):
    return (
        0 < len(s.strip()) <= n
        and len(s) <= n
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", s)
    )


def record(db, action, actor=None, subject=None):
    db.add(SecurityEvent(action=action, actor=actor, subject=subject))


async def audit(db, *args):
    record(db, *args)
    await db.commit()


async def challenge(request, token=None):
    if settings.VERCEL_ENV != "production" and not (
        settings.TURNSTILE_SECRET_KEY or settings.TURNSTILE_SITE_KEY
    ):
        return
    if token is None:
        token = (await request.form()).get("cf-turnstile-response", "")
    if (
        settings.TURNSTILE_SECRET_KEY
        and settings.TURNSTILE_SITE_KEY
        and isinstance(token, str)
        and 0 < len(token) <= 2048
    ):
        try:
            if await verify_turnstile(token):
                return
        except (ValueError, httpx.HTTPError, AttributeError):
            pass
    raise HTTPException(403, "Pengesahan gagal. Muat semula dan cuba lagi.")


async def alert_admin(db, event):
    try:
        pref = await db.get(SecurityPreference, 1)
        if (
            not pref
            or not pref.alerts
            or not settings.ADMIN_EMAIL
            or not settings.GOOGLE_SCRIPT_URL
            or len(settings.EMAIL_WEBHOOK_SECRET) < 32
        ):
            return
        for key, count, window in [(event, 1, 1800), ("all", 6, 86400)]:
            if not await check_rate_limit(
                db, hashlib.sha256(("alerts:" + key).encode()).hexdigest(), count, window
            ):
                return
        ok = False
        try:
            async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
                res = await client.post(
                    settings.GOOGLE_SCRIPT_URL,
                    json=dict(
                        key=settings.EMAIL_WEBHOOK_SECRET, to=settings.ADMIN_EMAIL, event=event
                    ),
                )
                ok = res.status_code == 200 and res.json().get("ok") is True
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
        await audit(db, "E-mel keselamatan dihantar" if ok else "E-mel keselamatan gagal")
    except Exception:
        await db.rollback()
