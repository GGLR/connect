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

    monkeypatch.setattr(intake, "limit", at_limit)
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
