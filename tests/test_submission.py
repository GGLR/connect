import asyncio
import secrets

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.complaint import Complaint, ComplaintCategory
from app.models.portal import Alert
from app.models.user import User  # noqa: F401 - register the user foreign key
from app.services import intake


@pytest.mark.asyncio
async def test_concurrent_submission(tmp_path, monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "race.db"))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with factory() as db:
        db.add(ComplaintCategory(name="drainage"))
        await db.commit()

    # Force both requests past the initial lookup before either can save.
    barrier = asyncio.Barrier(2)

    async def at_limit(db, *args):
        await db.commit()
        await asyncio.wait_for(barrier.wait(), 5)

    notified = []

    async def notify(db, cid):
        notified.append(cid)

    monkeypatch.setattr(intake, "reserve_submission", at_limit)
    monkeypatch.setattr(intake, "notify", notify)
    key = secrets.token_hex(32)

    async def submit():
        async with factory() as db:
            c = await intake.save(
                db,
                None,
                "drainage",
                "Meru",
                "Ujian",
                "Pengadu",
                "0123456789",
                True,
                submission_key=key,
            )
            return c.reference_number

    try:
        a, b = await asyncio.gather(submit(), submit())
        assert a == b
        assert len(notified) == 1
        async with factory() as db:
            for model in (Complaint, Alert):
                assert await db.scalar(select(func.count()).select_from(model)) == 1
    finally:
        await engine.dispose()


def test_shared_network_quotas(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from fastapi.testclient import TestClient
    from sqlalchemy import update

    from app.db.session import get_db
    from app.main import app
    from app.models.rate_limit import RateLimit

    engine = create_async_engine("sqlite+aiosqlite:///" + str(tmp_path / "limits.db"))
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def session():
        async with factory() as db:
            yield db

    async def init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as db:
            db.add(ComplaintCategory(name="drainage"))
            await db.commit()

    async def notify(db, cid):
        pass

    async def fill_network():
        async with factory() as db:
            key = intake._digest("submit-ip:testclient")
            count = await db.scalar(
                select(func.count()).select_from(RateLimit).where(RateLimit.key == key)
            )
            assert count == 4
            db.add_all([RateLimit(key=key) for _ in range(99 - count)])
            await db.commit()

    async def expire():
        async with factory() as db:
            await db.execute(
                update(RateLimit).values(created_at=datetime.now(UTC) - timedelta(minutes=61))
            )
            await db.commit()

    monkeypatch.setattr(intake, "notify", notify)
    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.portal.call(init)

        def report(phone, key=None):
            return client.post(
                "/aduan/baru",
                data=dict(
                    category="drainage",
                    location="Meru",
                    description="Ujian",
                    name="Test",
                    phone=phone,
                    consent="true",
                    submission_key=key or secrets.token_hex(32),
                ),
            )

        res = client.get("/aduan/baru")
        assert "HttpOnly" in res.headers["set-cookie"] and "Secure" in res.headers["set-cookie"]
        cookie = client.cookies[intake.BROWSER_COOKIE]
        key = secrets.token_hex(32)
        one = report("0121112222", key)
        assert one.status_code == 303
        assert report("+60 12-111 2222").status_code == 303
        assert report("0121112222", key).headers["location"] == one.headers["location"]
        denied = report("0130001111")
        assert denied.status_code == 429 and 0 < int(denied.headers["retry-after"]) <= 3600
        client.cookies.clear()
        assert report("60121112222").status_code == 429
        assert client.cookies[intake.BROWSER_COOKIE] != cookie
        assert report("0130001111").status_code == 303
        assert report("0130001111").status_code == 303
        client.portal.call(fill_network)
        client.cookies.clear()
        assert report("0140001111").status_code == 303
        assert report("0140001111").status_code == 429
        client.portal.call(expire)
        assert report("0140001111").status_code == 303
        client.portal.call(engine.dispose)
