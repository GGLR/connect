import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select

from app.models.portal import AdminSession, SecurityEvent
from app.models.rate_limit import RateLimit


async def check_rate_limit(db, key, limit, window_seconds):
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(select(func.pg_advisory_xact_lock(int(key[:15], 16))))
    now = datetime.now(UTC)
    count = await db.scalar(
        select(func.count())
        .select_from(RateLimit)
        .where(
            RateLimit.key == key, RateLimit.created_at >= now - timedelta(seconds=window_seconds)
        )
    )
    if count >= limit:
        await db.commit()
        return False
    db.add(RateLimit(key=key, created_at=now))
    if secrets.randbelow(32) == 0:
        await db.execute(delete(RateLimit).where(RateLimit.created_at < now - timedelta(days=1)))
        await db.execute(
            delete(SecurityEvent).where(SecurityEvent.created_at < now - timedelta(days=30))
        )
        await db.execute(delete(AdminSession).where(AdminSession.expires <= now))
    await db.commit()
    return True
