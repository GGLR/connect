from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import case, extract, func, select

from app.api.admin import admin, origin, templates, view
from app.db.session import get_db
from app.models.activity import Activity, ActivityPhoto
from app.services.guard import clean, record
from app.services.intake import checked_photo, limit

router = APIRouter()
TYPES = (
    "Gotong-royong",
    "Kebajikan",
    "Kesihatan",
    "Sukan dan rekreasi",
    "Pendidikan",
    "Alam sekitar",
    "Keselamatan",
    "Program kejiranan",
    "Lain-lain",
)
MONTHS = "Jan Feb Mac Apr Mei Jun Jul Ogo Sep Okt Nov Dis".split()
LIVE = Activity.published.is_(True)


def today():
    return datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()


@router.get("/aktiviti")
async def public(request: Request, year: int = 0, page: int = 1, db=Depends(get_db)):
    now = today()
    years = [
        int(n)
        for n in await db.scalars(
            select(extract("year", Activity.day))
            .where(LIVE)
            .distinct()
            .order_by(extract("year", Activity.day).desc())
        )
    ]
    if year not in years:
        year = years[0] if len(years) == 1 else 0
    conditions = (LIVE, extract("year", Activity.day) == year) if year else (LIVE,)
    month = extract("month", Activity.day)
    counts = [0] * 12
    attendance = upcoming = 0
    for m, n, people, future in await db.execute(
        select(
            month,
            func.count(),
            func.sum(case((Activity.day <= now, Activity.attendance), else_=0)),
            func.sum(case((Activity.day >= now, 1), else_=0)),
        )
        .where(*conditions)
        .group_by(month)
    ):
        counts[int(m) - 1] = n
        attendance += people or 0
        upcoming += future
    total = sum(counts)
    pages = max(1, (total + 8) // 9)
    page = max(1, min(page, pages))
    events = (
        await db.scalars(
            select(Activity)
            .where(*conditions)
            .order_by(
                case((Activity.day >= now, Activity.day)).asc().nulls_last(),
                Activity.day.desc(),
                Activity.starts.asc().nulls_last(),
                Activity.id.desc(),
            )
            .offset((page - 1) * 9)
            .limit(9)
        )
    ).all()
    return templates.TemplateResponse(
        request=request,
        name="aktiviti.html",
        context=dict(
            events=events,
            years=years,
            year=year,
            page=page,
            pages=pages,
            today=now,
            months=MONTHS,
            counts=counts,
            peak=max(1, max(counts)),
            total=total,
            upcoming=upcoming,
            attendance=attendance,
        ),
    )


async def image(db, pid, public_only):
    stmt = select(ActivityPhoto.data).join(Activity).where(ActivityPhoto.id == pid)
    if public_only:
        stmt = stmt.where(LIVE)
    data = await db.scalar(stmt)
    if not data:
        raise HTTPException(404)
    return Response(data, media_type="image/jpeg")


@router.get("/aktiviti/gambar/{pid}")
async def published_photo(pid: int, db=Depends(get_db)):
    return await image(db, pid, True)


@router.get("/admin/aktiviti/gambar/{pid}")
async def private_photo(pid: int, user=Depends(admin), db=Depends(get_db)):
    return await image(db, pid, False)


@router.get("/admin/aktiviti")
async def listing(request: Request, page: int = 1, user=Depends(admin), db=Depends(get_db)):
    page = max(1, min(page, 100000))
    events = (
        await db.scalars(
            select(Activity)
            .order_by(Activity.updated.desc(), Activity.id.desc())
            .offset(25 * (page - 1))
            .limit(26)
        )
    ).all()
    return view(
        request,
        user=user,
        activity_mode="list",
        events=events[:25],
        page=page,
        more=len(events) > 25,
    )


async def find(db, aid, lock=False):
    item = await db.get(Activity, aid, with_for_update=lock)
    if not item:
        raise HTTPException(404)
    return item


@router.get("/admin/aktiviti/baru")
@router.get("/admin/aktiviti/{aid:int}")
async def form(request: Request, aid: int = 0, user=Depends(admin), db=Depends(get_db)):
    event = await find(db, aid) if aid else None
    return view(request, user=user, activity_mode="edit", event=event, types=TYPES)


@router.post("/admin/aktiviti/baru", dependencies=[Depends(origin)])
@router.post("/admin/aktiviti/{aid:int}", dependencies=[Depends(origin)])
async def save_event(request: Request, aid: int = 0, user=Depends(admin), db=Depends(get_db)):
    await limit(db, request, "aktiviti", 30, 600)
    async with request.form(max_files=6, max_fields=24) as form:

        def value(key):
            field = form.get(key, "")
            if not isinstance(field, str):
                raise HTTPException(422, "Medan tidak sah.")
            return field.strip()

        def invalid(message):
            raise HTTPException(422, message)

        fields = {}
        for key, size in dict(title=160, location=250, details=4000, organizer=160).items():
            fields[key] = value(key)
            if (fields[key] and not clean(fields[key], size)) or (
                not fields[key] and key in ("title", "location")
            ):
                invalid("Semak perkara, lokasi dan panjang teks.")
        if value("category") not in TYPES or value("action") not in ("draft", "publish"):
            invalid("Semak kategori dan tindakan.")
        try:
            day = date.fromisoformat(value("day"))
            starts = time.fromisoformat(value("starts")) if value("starts") else None
            ends = time.fromisoformat(value("ends")) if value("ends") else None
            people = int(value("attendance")) if value("attendance") else None
        except ValueError:
            invalid("Semak tarikh, masa dan bilangan peserta.")
        if any(t and t.tzinfo for t in (starts, ends)) or (ends and (not starts or starts >= ends)):
            invalid("Masa tamat mesti selepas masa mula pada hari yang sama.")
        if people is not None and (not 0 <= people <= 1000000 or day > today()):
            invalid("Isi kehadiran sebenar pada atau selepas tarikh aktiviti.")
        uploads = []
        size = 0
        for f in form.getlist("photos"):
            if not getattr(f, "filename", None):
                continue
            size += f.size
            if size > 4000000 or len(uploads) >= 4:
                invalid("Maksimum empat foto dan 4 MB bagi setiap muat naik.")
            uploads.append(ActivityPhoto(data=await checked_photo(db, await f.read())))
        item = await find(db, aid, True) if aid else Activity()
        removed = set(form.getlist("remove"))
        keep = [p for p in item.photos if str(p.id) not in removed]
        if len(keep) + len(uploads) > 4:
            invalid("Maksimum empat foto bagi satu aktiviti.")
        item.photos = keep + uploads
        for key, v in fields.items():
            setattr(item, key, v)
        item.day, item.starts, item.ends, item.attendance = day, starts, ends, people
        item.category = value("category")
        item.editor = user.id
        item.published = value("action") == "publish"
        db.add(item)
        await db.flush()
        record(db, "Terbit aktiviti" if item.published else "Draf aktiviti", user.id, item.id)
        if uploads:
            record(db, "Foto aktiviti", user.id, item.id)
        await db.commit()
    return RedirectResponse("/admin/aktiviti", 303)
