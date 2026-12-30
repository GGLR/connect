"""Read-only JKP timeline from scheduled Apify results."""

import asyncio
import os
import re
import time
from datetime import UTC, datetime
from functools import lru_cache
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.concurrency import run_in_threadpool

from app.api.admin import admin, templates, view
from app.db.session import get_db
from app.models.jkp import JKPPost as Post
from app.models.jkp import Sync
from app.services.guard import audit, clean
from app.services.intake import limit
from app.services.jkp_report import report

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


PROFILE_URL = FB + "/profile.php?id=" + PROFILE
ZONE = ZoneInfo("Asia/Kuala_Lumpur")
TASK = "Mq1WlcGsAU2eMMAEl"
API = "https://api.apify.com/v2"


@lru_cache
def sessions():
    url = make_url(os.environ["JKP_DATABASE_URL"]).set(drivername="postgresql+psycopg")
    return async_sessionmaker(
        create_async_engine(
            url, poolclass=NullPool, hide_parameters=True, connect_args={"prepare_threshold": None}
        ),
        expire_on_commit=False,
    )


async def jkp_db():
    if not os.getenv("JKP_DATABASE_URL"):
        yield None
        return
    async with sessions()() as db:
        yield db


def parse_post(raw):
    if (
        not isinstance(raw, dict)
        or raw.get("facebookUrl") != PROFILE_URL
        or raw.get("pageName") != "Halim-Redzuan"
    ):
        return None
    fid = str(raw.get("postId", ""))
    if not re.fullmatch(r"[0-9]{5,64}", fid):
        return None
    try:
        stamp = datetime.fromisoformat(raw["time"].replace(" UTC", "+00:00"))
        if stamp.tzinfo is None:
            return None
    except (KeyError, ValueError, TypeError, AttributeError):
        return None
    try:
        link = source_link(raw.get("url") or "")
    except (HTTPException, AttributeError, TypeError):
        link = f"{FB}/{PROFILE}/posts/{fid}"
    message = raw.get("text") or ""
    if not isinstance(message, str) or (message and not clean(message, 64000)):
        return None
    message = message.strip()
    category = next(
        (k for k, words in RULES.items() if any(w in message.casefold() for w in words)),
        "Program komuniti",
    )
    title, _, body = message.partition("\n")
    if len(title) > 140:
        title, body = "Hantaran Facebook", message
    return Post(
        fb_id=fid,
        posted_at=stamp,
        title=title or "Hantaran Facebook",
        body=body.strip(),
        source=link,
        day=stamp.astimezone(ZONE).date(),
        location="",
        category=category,
        published=True,
        editor=0,
    )


async def fetch_feed(token, after, *, run_limit=28):
    items = []
    async with httpx.AsyncClient(timeout=5, headers={"Authorization": "Bearer " + token}) as client:
        r = await client.get(
            f"{API}/actor-tasks/{TASK}/runs",
            params={"status": "SUCCEEDED", "limit": run_limit, "desc": "true"},
        )
        r.raise_for_status()
        runs = r.json()["data"]["items"]
        for run in runs:
            if (
                after
                and datetime.fromisoformat(run["finishedAt"]).timestamp() < after.timestamp() - 120
            ):
                break
            dataset = run["defaultDatasetId"]
            if not re.fullmatch("[A-Za-z0-9]{10,32}", dataset):
                raise ValueError
            res = await client.get(
                f"{API}/datasets/{dataset}/items",
                params={
                    "format": "json",
                    "fields": "facebookUrl,pageName,postId,time,text,url",
                    "limit": 5,
                },
            )
            res.raise_for_status()
            rows = res.json()
            if not isinstance(rows, list):
                raise ValueError
            items.extend(rows)
    return items


async def sync(db):
    token = os.getenv("JKP_APIFY_TOKEN")
    if not token:
        return "pending"
    if db.bind.dialect.name == "postgresql" and not await db.scalar(
        text("SELECT pg_try_advisory_xact_lock(424203)")
    ):
        return "busy"
    status = await db.get(Sync, 1)
    now = datetime.now(UTC)
    if status and status.checked and now.timestamp() - status.checked.timestamp() < 600:
        return "ready" if status.ok else "error"
    if status is None:
        status = Sync(id=1)
        db.add(status)
    try:
        async with asyncio.timeout(14):
            raw = await fetch_feed(token, status.checked if status.ok else None)
        records = {p.fb_id: p for row in raw if (p := parse_post(row))}
        if raw and not records:
            raise ValueError
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        status.checked, status.ok = now, False
        await db.commit()
        return "error"
    for p in records.values():
        existing = await db.scalar(
            select(Post).where((Post.fb_id == p.fb_id) | (Post.source == p.source)).limit(1)
        )
        if not existing:
            db.add(p)
        elif existing.fb_id == p.fb_id and (existing.body, existing.title) != (p.body, p.title):
            existing.title, existing.body, existing.category = p.title, p.body, p.category
    status.checked, status.ok = now, True
    await db.commit()
    return "ready"


_latest_lock = asyncio.Lock()
_latest = (0.0, [], "pending")


async def latest_feed():
    """Read the latest scheduled result without accessing another environment's DB."""
    global _latest
    token = os.getenv("JKP_APIFY_TOKEN")
    if not token:
        return [], "pending"
    async with _latest_lock:
        expires, posts, state = _latest
        if time.monotonic() < expires:
            return posts, state
        try:
            async with asyncio.timeout(10):
                raw = await fetch_feed(token, None, run_limit=1)
            unique = {p.fb_id: p for row in raw if (p := parse_post(row))}
            if not unique:
                raise ValueError
            posts = sorted(unique.values(), key=lambda p: p.posted_at, reverse=True)
            state = "ready"
        except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            state = "error"
        _latest = (time.monotonic() + (600 if state == "ready" else 60), posts, state)
        return posts, state


async def feed(db):
    if db is None:
        return await latest_feed()
    state = await sync(db)
    rows = (
        await db.scalars(
            select(Post)
            .where(Post.published.is_(True))
            .order_by(Post.posted_at.desc(), Post.id.desc())
        )
    ).all()
    return rows, state


def listing(rows, state, page):
    page = max(1, min(page, 100000))
    return dict(
        posts=rows[(page - 1) * 10 : page * 10],
        page=page,
        more=len(rows) > page * 10,
        months=MONTHS,
        profile=PROFILE_URL,
        feed_state=state,
    )


@router.get("/jkp-42b")
async def public(request: Request, page: int = 1, db=Depends(jkp_db)):
    rows, state = await feed(db)
    return templates.TemplateResponse(request, "jkp.html", listing(rows, state, page))


def period(rows, year, month=0):
    if not 2000 <= year <= 2100 or not 0 <= month <= 12:
        raise HTTPException(422, "Semak tempoh.")
    return [p for p in rows if p.day.year == year and (not month or p.day.month == month)]


@router.get(HOME)
async def dashboard(
    request: Request,
    year: int | None = None,
    page: int = 1,
    user=Depends(admin),
    db=Depends(jkp_db),
):
    year = year or today().year
    rows, state = await feed(db)
    counts = [0] * 12
    groups = {}
    for p in period(rows, year):
        counts[p.day.month - 1] += 1
        groups[p.category] = groups.get(p.category, 0) + 1
    return view(
        request,
        user=user,
        jkp=True,
        year=year,
        groups=sorted(groups.items(), key=lambda pair: -pair[1]),
        counts=counts,
        peak=max(1, max(counts)),
        **listing(rows, state, page),
    )


@router.get(HOME + "/laporan.pdf")
async def pdf(
    request: Request,
    year: int,
    month: int = 0,
    user=Depends(admin),
    portal=Depends(get_db),
    db=Depends(jkp_db),
):
    await limit(portal, request, "jkp-pdf", 10, 600)
    posts, state = await feed(db)
    if state != "ready" and not posts:
        raise HTTPException(503, "Suapan Facebook belum tersedia.")
    rows = period(posts, year, month)
    if not rows:
        raise HTTPException(404, "Tiada hantaran bagi tempoh ini.")
    label = f"{MONTHS[month - 1]} {year}" if month else str(year)
    content = await run_in_threadpool(report, rows[::-1], label)
    await audit(portal, "Laporan JKP", user.id)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="JKP-N42B-{year}-{month:02}.pdf"'},
    )
