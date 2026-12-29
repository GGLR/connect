import hashlib
import io
import re
import secrets
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps
from sqlalchemy import and_, or_, select, update

from app.core.config import settings
from app.core.rate_limit import check_rate_limit
from app.models.complaint import Complaint, ComplaintCategory
from app.models.portal import Alert, Photo

CATEGORIES = dict(
    drainage="Saliran",
    streetlight="Lampu Jalan",
    pothole="Lubang Jalan",
    flood="Banjir",
    other="Lain-lain",
)
STATES = dict(
    new="Baharu",
    review="Dalam semakan",
    active="Dalam tindakan",
    referred="Dirujuk",
    closed="Selesai",
    rejected="Ditolak",
)


def normalize(phone):
    return re.sub(r"[ ()-]", "", phone)


async def limit(db, request, action, count, window=600):
    if db is None:
        raise HTTPException(503, "Pangkalan data belum tersedia.")
    ip = request.client.host if request.client else "unknown"
    key = hashlib.sha256(f"{action}:{ip}".encode()).hexdigest()
    if not await check_rate_limit(db, key, count, window):
        raise HTTPException(429, "Terlalu banyak percubaan. Cuba lagi kemudian.")


def compress(data):
    if len(data) > 4_000_000:
        raise HTTPException(413, "Saiz foto melebihi 4 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > 20000000:
                raise ValueError()
            im.thumbnail((1400, 1400))
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            target = io.BytesIO()
            rgb.save(target, "JPEG", quality=78)
            return target.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(
            422, "Foto tidak sah. Gunakan JPEG, PNG atau WebP sehingga 20 MP."
        ) from exc


async def notify(db, cid):
    # The complaint was already committed. Keep failed notifications available for retry.
    try:
        if (
            not settings.ADMIN_EMAIL
            or not settings.GOOGLE_SCRIPT_URL
            or len(settings.EMAIL_WEBHOOK_SECRET) < 32
        ):
            return
        task = await db.scalar(
            update(Alert)
            .where(
                Alert.complaint_id == cid,
                or_(
                    Alert.state.in_(["pending", "failed"]),
                    and_(
                        Alert.state == "sending",
                        Alert.updated < datetime.now(UTC) - timedelta(minutes=5),
                    ),
                ),
            )
            .values(state="sending", attempts=Alert.attempts + 1)
            .returning(Alert.complaint_id)
        )
        if task is None:
            await db.rollback()
            return
        ref, category = (
            await db.execute(
                select(Complaint.reference_number, ComplaintCategory.name)
                .join(ComplaintCategory)
                .where(Complaint.id == cid)
            )
        ).one()
        await db.commit()
        ok = False
        try:
            async with httpx.AsyncClient(timeout=6, follow_redirects=True) as client:
                resp = await client.post(
                    settings.GOOGLE_SCRIPT_URL,
                    json={
                        "to": settings.ADMIN_EMAIL,
                        "key": settings.EMAIL_WEBHOOK_SECRET,
                        "ref": ref,
                        "category": CATEGORIES[category],
                    },
                )
                ok = resp.status_code == 200 and resp.json().get("ok") is True
        except (httpx.HTTPError, ValueError, AttributeError):
            pass
        await db.execute(
            update(Alert).where(Alert.complaint_id == cid).values(state="sent" if ok else "failed")
        )
        await db.commit()
    except Exception:
        await db.rollback()


async def save(db, request, category, location, description, name, phone, consent, photo=None):
    await limit(db, request, "submit", 10, 3600)
    phone = normalize(phone)
    if (
        not consent
        or not re.fullmatch(r"[+]?[0-9]{8,15}", phone)
        or not all(
            0 < len(s.strip()) <= n for s, n in [(name, 255), (description, 5000), (location, 255)]
        )
    ):
        raise HTTPException(422, "Semak nama, telefon, lokasi, keterangan dan persetujuan.")
    field = ComplaintCategory.id if isinstance(category, int) else ComplaintCategory.name
    cat = await db.scalar(
        select(ComplaintCategory).where(field == category, ComplaintCategory.is_active.is_(True))
    )
    if not cat or cat.name not in CATEGORIES:
        raise HTTPException(422, "Kategori tidak sah.")
    c = Complaint(
        reference_number="MERU" + secrets.token_hex(12).upper(),
        category_id=cat.id,
        location=location.strip(),
        description=description.strip(),
        name=name.strip(),
        phone=phone,
        consent=True,
        status="new",
    )
    db.add(c)
    await db.flush()
    if photo and photo.filename:
        db.add(Photo(complaint_id=c.id, data=compress(await photo.read(4_000_001))))
    db.add(Alert(complaint_id=c.id))
    await db.commit()
    db.expunge(c)
    await notify(db, c.id)
    return c
