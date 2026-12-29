"""JKP 42B. Links and original editorial notes only. No fetch of user-supplied URLs."""

import os
import re
from datetime import date, datetime
from functools import lru_cache
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import extract, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.concurrency import run_in_threadpool

from app.api.admin import admin, origin, templates, view
from app.db.session import get_db
from app.models.jkp import JKPPost as Post
from app.services.guard import audit, clean
from app.services.intake import limit
from app.services.jkp_report import report


@lru_cache
def sessions():
    url = os.getenv("JKP_DATABASE_URL")
    if not url:
        raise HTTPException(503, "Sambungan JKP belum tersedia.")
    engine = create_async_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"prepare_threshold": None},
    )
    return async_sessionmaker(engine, expire_on_commit=False)


async def jkp_db(request: Request):
    if (
        os.getenv("VERCEL_ENV") == "preview"
        and not os.getenv("JKP_DATABASE_URL")
        and request.method == "GET"
        and request.url.path in {"/jkp-42b", HOME}
    ):
        yield None
        return
    async with sessions()() as session:
        yield session


router = APIRouter()
PROFILE = "61585932938642"
FB = "https://www.facebook.com"
HOME = "/admin/jkp-42b"
MONTHS = "Jan Feb Mac Apr Mei Jun Jul Ogo Sep Okt Nov Dis".split()
RULES = {
    "Gotong-royong": ("gotong", "plogging"),
    "Infrastruktur": ("jalan", "lampu", "longkang", "saliran", "penyelenggaraan"),
    "Kebajikan": ("bantuan", "sumbangan", "asnaf", "kebajikan"),
    "Lawatan tapak": ("lawatan tapak", "tinjauan"),
    "Penyelesaian aduan": ("aduan",),
    "Mesyuarat": ("mesyuarat", "perbincangan"),
    "Keselamatan": ("keselamatan", "rondaan"),
    "Alam sekitar": ("kitar semula", "alam sekitar", "pokok"),
    "Perayaan dan keagamaan": ("perayaan", "ramadan", "hari raya", "deepavali", "krismas"),
    "Program komuniti": (),
}


def today():
    return datetime.now(ZoneInfo("Asia/Kuala_Lumpur")).date()


def source_link(value):
    invalid = HTTPException(422, "Masukkan pautan terus hantaran Facebook, video atau reel.")
    if not clean(value, 2048) or re.search(r"[\s\\]", value):
        raise invalid
    try:
        url = urlsplit(value)
    except ValueError:
        raise invalid
    if url.scheme != "https" or url.netloc.lower() not in {
        "facebook.com",
        "www.facebook.com",
        "m.facebook.com",
        "web.facebook.com",
    }:
        raise invalid
    path = url.path.rstrip("/")
    if len(path) > 450:
        raise invalid
    if re.fullmatch(
        r"/(?:(?:[A-Za-z0-9._-]+/)?(?:posts|videos|reel)|share(?:/[prv])?)/[A-Za-z0-9_-]{3,300}",
        path,
    ):
        return FB + path
    args = parse_qs(url.query)
    if path in {"/story.php", "/permalink.php"} and args.get("id") == [PROFILE]:
        code = args.get("story_fbid", [""])[0]
        if re.fullmatch("[A-Za-z0-9_-]{3,300}", code):
            return f"{FB}/{PROFILE}/posts/{code}"
    if path in {"/photo", "/photo.php"} and re.fullmatch("[0-9]{3,40}", args.get("fbid", [""])[0]):
        return FB + "/photo/?fbid=" + args["fbid"][0]
    raise invalid


async def listing(db, page, public):
    if db is None:
        return dict(
            posts=[],
            page=1,
            more=False,
            months=MONTHS,
            profile=FB + "/profile.php?id=" + PROFILE,
            offline=True,
        )
    stmt = select(Post)
    if public:
        stmt = stmt.where(Post.published.is_(True))
    page = max(1, min(page, 100000))
    rows = (
        await db.scalars(
            stmt.order_by(Post.day.desc(), Post.id.desc()).offset((page - 1) * 10).limit(11)
        )
    ).all()
    return dict(
        posts=rows[:10],
        page=page,
        more=len(rows) > 10,
        months=MONTHS,
        profile=FB + "/profile.php?id=" + PROFILE,
    )


@router.get("/jkp-42b")
async def public(request: Request, page: int = 1, db=Depends(jkp_db)):
    return templates.TemplateResponse(request, "jkp.html", await listing(db, page, True))


def period(year, month=0):
    if not 2000 <= year <= 2100 or not 0 <= month <= 12:
        raise HTTPException(422, "Semak tempoh.")
    start = date(year, month or 1, 1)
    end = date(year + 1, 1, 1) if month in (0, 12) else date(year, month + 1, 1)
    return Post.published.is_(True), Post.day >= start, Post.day < end


@router.get(HOME)
async def dashboard(
    request: Request,
    year: int | None = None,
    page: int = 1,
    edit: int = 0,
    user=Depends(admin),
    db=Depends(jkp_db),
    portal=Depends(get_db),
):
    year = year or today().year
    month = extract("month", Post.day)
    counts = [0] * 12
    groups = {}
    summary = (
        await db.execute(
            select(month, Post.category, func.count())
            .where(*period(year))
            .group_by(month, Post.category)
        )
        if db is not None
        else []
    )
    for m, category, count in summary:
        counts[int(m) - 1] += count
        groups[category] = groups.get(category, 0) + count
    item = await db.get(Post, edit) if edit and db is not None else None
    if edit and not item:
        raise HTTPException(404)
    return view(
        request,
        user=user,
        jkp=True,
        year=year,
        today=today(),
        item=item,
        types=RULES,
        groups=sorted(groups.items(), key=lambda pair: -pair[1]),
        counts=counts,
        peak=max(1, max(counts)),
        **await listing(db, page, False),
    )


@router.post(HOME, dependencies=[Depends(origin)])
async def save(
    request: Request,
    day: date = Form(...),
    title: str = Form(...),
    body: str = Form(...),
    source: str = Form(...),
    location: str = Form(""),
    category: str = Form(""),
    action: str = Form(...),
    pid: int = Form(0),
    user=Depends(admin),
    db=Depends(jkp_db),
    portal=Depends(get_db),
):
    await limit(portal, request, "jkp", 30, 600)
    if (
        not clean(title, 160)
        or not clean(body, 5000)
        or (location and not clean(location, 160))
        or day > today()
        or day.year < 2000
        or action not in ("draft", "publish")
    ):
        raise HTTPException(422, "Semak tarikh dan butiran rekod.")
    source = source_link(source.strip())
    if not category:
        content = (title + " " + body).casefold()
        category = next(
            (k for k, words in RULES.items() if any(w in content for w in words)),
            "Program komuniti",
        )
    if category not in RULES:
        raise HTTPException(422, "Kategori tidak sah.")
    row = await db.get(Post, pid, with_for_update=True) if pid else Post()
    if not row:
        raise HTTPException(404)
    row.title, row.body, row.day = title.strip(), body.strip(), day
    row.location, row.source, row.category = location.strip(), source, category
    row.editor, row.published = user.id, action == "publish"
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Pautan ini sudah direkodkan. Sunting rekod sedia ada.")
    await audit(portal, "Terbit JKP" if row.published else "Draf JKP", user.id, row.id)
    return RedirectResponse(f"{HOME}?year={day.year}#records", 303)


@router.post(HOME + "/{pid}/status", dependencies=[Depends(origin)])
async def status(
    pid: int,
    action: str = Form(...),
    user=Depends(admin),
    db=Depends(jkp_db),
    portal=Depends(get_db),
):
    row = await db.get(Post, pid, with_for_update=True)
    if not row or action not in ("publish", "hide"):
        raise HTTPException(404)
    row.published = action == "publish"
    row.editor = user.id
    await db.commit()
    await audit(portal, "Terbit JKP" if row.published else "Sembunyi JKP", user.id, pid)
    return RedirectResponse(f"{HOME}?year={row.day.year}#records", 303)


@router.get(HOME + "/laporan.pdf")
async def pdf(
    request: Request,
    year: int,
    month: int = 0,
    user=Depends(admin),
    db=Depends(jkp_db),
    portal=Depends(get_db),
):
    await limit(portal, request, "jkp-pdf", 10, 600)
    rows = (
        await db.scalars(select(Post).where(*period(year, month)).order_by(Post.day, Post.id))
    ).all()
    if not rows:
        raise HTTPException(404, "Tiada rekod diterbitkan bagi tempoh ini.")
    label = f"{MONTHS[month - 1]} {year}" if month else str(year)
    content = await run_in_threadpool(report, rows, label)
    await audit(portal, "Laporan JKP", user.id)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="JKP-42B-{year}-{month:02}.pdf"'},
    )
