from datetime import date, datetime

from sqlalchemy import Date, DateTime, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class JKPBase(DeclarativeBase):
    pass


class JKPPost(JKPBase):
    __tablename__ = "jkp42b_posts"
    id: Mapped[int] = mapped_column(primary_key=True)
    fb_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    day: Mapped[date] = mapped_column(Date, index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str]
    location: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(512), unique=True)
    published: Mapped[bool] = mapped_column(default=False)
    editor: Mapped[int] = mapped_column()
    updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def display_title(self) -> str:
        # Earlier imports used the inferred category for long untitled posts.
        if self.body and self.title in (self.category, "Hantaran Facebook"):
            return ""
        return self.title


class Sync(JKPBase):
    __tablename__ = "jkp_sync"
    id: Mapped[int] = mapped_column(primary_key=True)
    checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool | None]
