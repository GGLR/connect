from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rate_limit import RateLimit


async def check_rate_limit(
    db: AsyncSession, key: str, limit: int, window_seconds: int
) -> bool:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(seconds=window_seconds)
    result = await db.execute(
        select(RateLimit).where(
            RateLimit.key == key, RateLimit.created_at >= window_start
        )
    )
    count = len(result.scalars().all())
    if count >= limit:
        return False
    db.add(RateLimit(key=key, created_at=now))
    await db.commit()
    return True
