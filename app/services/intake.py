import hashlib
import hmac
import io
import json
import re
import secrets
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.rate_limit import check_rate_limit
from app.models.complaint import Complaint, ComplaintCategory
from app.models.portal import Alert, ExtraPhoto, Photo
from app.services.guard import alert_admin, audit, clean, record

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
    if settings.VERCEL or settings.MERU_RUNTIME_URL:
        ip = request.headers.get("x-vercel-forwarded-for", ip).split(",")[0].strip()
    key = hmac.digest(
        (settings.EMAIL_WEBHOOK_SECRET or settings.DATABASE_URL or settings.SECRET_KEY).encode(),
        f"{action}:{ip}".encode(),
        "sha256",
    ).hex()
    if not await check_rate_limit(db, key, count, window):
        if await check_rate_limit(
            db, hashlib.sha256(("block:" + key).encode()).hexdigest(), 1, window
        ):
            await audit(db, "Disekat · " + action)
            if action == "login":
                await alert_admin(db, "blocked")
        raise HTTPException(429, "Terlalu banyak percubaan. Cuba lagi kemudian.")


def compress(data):
    if len(data) > 4_000_000:
        raise HTTPException(413, "Saiz foto melebihi 4 MB.")
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as im:
            if getattr(im, "is_animated", False) or im.width * im.height > 20000000:
                raise ValueError()
            im.thumbnail((1400, 1400))
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            rgb.info.clear()
            target = io.BytesIO()
            rgb.save(target, "JPEG", quality=78)
            return target.getvalue()
    except (OSError, SyntaxError, OverflowError, ValueError, Image.DecompressionBombError) as exc:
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


async def checked_photo(db, data):
    try:
        return await run_in_threadpool(compress, data)
    except HTTPException:
        await audit(db, "Foto ditolak")
        raise


async def existing_submission(db, key_hash, payload_hash):
    row = await db.scalar(select(Complaint).where(Complaint.submission_hash == key_hash))
    if row and row.payload_hash != payload_hash:
        raise HTTPException(
            409, "Aduan asal sudah direkodkan. Semak status sebelum membuat aduan baharu."
        )
    return row


async def save(
    db,
    request,
    category,
    location,
    description,
    name,
    phone,
    consent,
    *,
    photos=None,
    submission_key=None,
):
    if db is None:
        raise HTTPException(503, "Pangkalan data belum tersedia.")
    files = [f for f in photos or [] if f.filename]
    if len(files) > 4:
        raise HTTPException(422, "Maksimum empat gambar setiap aduan.")
    raw = []
    remaining = 4_000_000
    for upload in files:
        chunk = await upload.read(remaining + 1)
        remaining -= len(chunk)
        if remaining < 0:
            raise HTTPException(413, "Jumlah saiz gambar melebihi 4 MB.")
        raw.append(chunk)
    hashes = [hashlib.sha256(data).hexdigest() for data in raw]
    key_hash = payload_hash = None
    if submission_key:
        key_hash = hashlib.sha256(submission_key.encode()).hexdigest()
        fields = [
            submission_key,
            category,
            location,
            description,
            name,
            phone,
            consent,
            # Keep pre-gallery retry fingerprints valid for zero or one image.
            hashes if len(hashes) > 1 else (hashes[0] if hashes else None),
        ]
        payload_hash = hashlib.sha256(json.dumps(fields).encode()).hexdigest()
        # A response may be lost after commit. A retry must work even at the quota.
        previous = await existing_submission(db, key_hash, payload_hash)
        if previous:
            return previous
    await limit(db, request, "submit", 5, 3600)
    phone = normalize(phone)
    if (
        not consent
        or not re.fullmatch(r"[+]?[0-9]{8,15}", phone)
        or not all(clean(s, n) for s, n in [(name, 150), (description, 5000), (location, 255)])
    ):
        raise HTTPException(422, "Semak nama, telefon, lokasi, keterangan dan persetujuan.")
    if isinstance(category, str) and category not in CATEGORIES:
        raise HTTPException(422, "Kategori tidak sah.")
    images = [await checked_photo(db, data) for data in raw]
    field = ComplaintCategory.id if isinstance(category, int) else ComplaintCategory.name
    cat = await db.scalar(
        select(ComplaintCategory).where(field == category, ComplaintCategory.is_active.is_(True))
    )
    if not cat or cat.name not in CATEGORIES:
        raise HTTPException(422, "Kategori tidak sah.")
    c = Complaint(
        submission_hash=key_hash,
        payload_hash=payload_hash,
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
    try:
        await db.flush()
    except IntegrityError:
        # A concurrent request committed after the first lookup. Only the winner notifies.
        await db.rollback()
        if key_hash:
            previous = await existing_submission(db, key_hash, payload_hash)
            if previous:
                return previous
        raise
    if images:
        db.add(Photo(complaint_id=c.id, data=images[0]))
        for position, data in enumerate(images[1:], 2):
            db.add(ExtraPhoto(complaint_id=c.id, position=position, data=data))
        record(db, "Foto aduan", None, c.id)
    db.add(Alert(complaint_id=c.id))
    await db.commit()
    db.expunge(c)
    await notify(db, c.id)
    return c
