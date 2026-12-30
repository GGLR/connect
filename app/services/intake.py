import hashlib
import hmac
import io
import json
import math
import re
import secrets
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException
from PIL import Image, ImageOps
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.rate_limit import check_rate_limit
from app.models.complaint import Complaint, ComplaintCategory
from app.models.portal import Alert, ExtraPhoto, Photo, VolunteerLetter, VolunteerRequest
from app.models.rate_limit import RateLimit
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


BROWSER_COOKIE = "__Host-meru-intake"
SUBMISSION_WINDOW = 3600


def _digest(value):
    secret = (
        settings.EMAIL_WEBHOOK_SECRET
        or settings.MERU_RUNTIME_URL
        or settings.DATABASE_URL
        or settings.SECRET_KEY
    )
    return hmac.digest(secret.encode(), value.encode(), "sha256").hex()


def browser_cookie(request):
    cookie = request.cookies.get(BROWSER_COOKIE, "")
    if re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", cookie):
        token, signature = cookie.split(".")
        if hmac.compare_digest(signature, _digest("cookie:" + token)):
            return cookie
    token = secrets.token_hex(16)
    return token + "." + _digest("cookie:" + token)


def _client_ip(request):
    ip = request.client.host if request.client else "unknown"
    if settings.VERCEL or settings.MERU_RUNTIME_URL:
        ip = request.headers.get("x-vercel-forwarded-for", ip).split(",")[0].strip()
    return ip


def _phone_key(phone, scope="submit"):
    # Canonicalise Malaysian dialling prefixes for the quota only.
    digits = phone.removeprefix("+").removeprefix("00")
    if digits.startswith("60"):
        digits = "60" + digits[2:].removeprefix("0")
    elif digits.startswith("0"):
        digits = "60" + digits[1:]
    return _digest(scope + "-phone:" + digits)


async def reserve_submission(db, request, phone, key_hash, payload_hash, model=Complaint):
    scope = "volunteer" if model is VolunteerRequest else "submit"
    label = "permohonan" if model is VolunteerRequest else "aduan"
    # All three counters commit with the submission, never on a rejected request.
    quotas = {
        _digest(scope + "-ip:" + _client_ip(request)): 100,
        _digest(scope + "-browser:" + request.state.intake_cookie): 2,
        _phone_key(phone, scope): 2,
    }
    if db.get_bind().dialect.name == "postgresql":
        # A stable order avoids deadlocks between overlapping sets of keys.
        for lock_id in sorted({int(key[:15], 16) for key in quotas}):
            await db.execute(select(func.pg_advisory_xact_lock(lock_id)))
        if key_hash:
            previous = await existing_submission(db, key_hash, payload_hash, model)
            if previous:
                return previous
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=SUBMISSION_WINDOW)
    rows = await db.execute(
        select(RateLimit.key, RateLimit.created_at)
        .where(RateLimit.key.in_(quotas), RateLimit.created_at > cutoff)
        .order_by(RateLimit.created_at.desc())
    )
    times = {key: [] for key in quotas}
    for key, stamp in rows:
        times[key].append(stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC))
    blocked = [times[key][cap - 1] for key, cap in quotas.items() if len(times[key]) >= cap]
    if blocked:
        wait = max(1, math.ceil((max(blocked) - cutoff).total_seconds()))
        block_key = _digest("block-" + scope + ":" + _client_ip(request))
        if await check_rate_limit(db, block_key, 1, SUBMISSION_WINDOW):
            await audit(db, "Disekat · " + scope)
        raise HTTPException(
            429,
            f"Had penghantaran {label} telah dicapai. Cuba lagi dalam {math.ceil(wait / 60)} minit.",
            headers={"Retry-After": str(wait)},
        )
    if secrets.randbelow(32) == 0:
        await db.execute(delete(RateLimit).where(RateLimit.created_at < now - timedelta(days=1)))
    db.add_all([RateLimit(key=key, created_at=now) for key in quotas])
    return None


async def limit(db, request, action, count, window=600):
    if db is None:
        raise HTTPException(503, "Pangkalan data belum tersedia.")
    key = hmac.digest(
        (settings.EMAIL_WEBHOOK_SECRET or settings.DATABASE_URL or settings.SECRET_KEY).encode(),
        f"{action}:{_client_ip(request)}".encode(),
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


async def existing_submission(db, key_hash, payload_hash, model=Complaint):
    row = await db.scalar(select(model).where(model.submission_hash == key_hash))
    if row and row.payload_hash != payload_hash:
        if model is VolunteerRequest:
            raise HTTPException(
                409, "Permohonan asal telah diterima. Buka borang baharu untuk permohonan lain."
            )
        raise HTTPException(
            409, "Aduan asal sudah direkodkan. Semak status sebelum membuat aduan baharu."
        )
    return row


async def read_photos(photos):
    files = [f for f in photos or [] if f.filename]
    if len(files) > 4:
        raise HTTPException(422, "Maksimum empat gambar setiap penghantaran.")
    raw = []
    remaining = 4_000_000
    for upload in files:
        chunk = await upload.read(remaining + 1)
        remaining -= len(chunk)
        if remaining < 0:
            raise HTTPException(413, "Jumlah saiz gambar melebihi 4 MB.")
        raw.append(chunk)
    return raw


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
    raw = await read_photos(photos)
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
    previous = await reserve_submission(db, request, phone, key_hash, payload_hash)
    if previous:
        return previous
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


async def save_volunteer(db, request, submission_key, fields, photos):
    raw = await read_photos(photos)
    key = hashlib.sha256(submission_key.encode()).hexdigest()
    payload = hashlib.sha256(
        json.dumps(
            [fields, [hashlib.sha256(data).hexdigest() for data in raw]], sort_keys=True
        ).encode()
    ).hexdigest()
    if await existing_submission(db, key, payload, VolunteerRequest):
        return
    images = [await checked_photo(db, data) for data in raw]
    if await reserve_submission(db, request, fields["phone"], key, payload, VolunteerRequest):
        return
    item = VolunteerRequest(**fields, submission_hash=key, payload_hash=payload)
    db.add(item)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        if await existing_submission(db, key, payload, VolunteerRequest):
            return
        raise
    for i, data in enumerate(images, 1):
        db.add(VolunteerLetter(request_id=item.id, position=i, data=data))
    if images:
        record(db, "Surat permohonan KRT", None, item.id)
    await db.commit()
