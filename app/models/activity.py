from datetime import date, datetime, time

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Activity(Base):
    __tablename__ = "community_activities"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    day: Mapped[date] = mapped_column(index=True)
    starts: Mapped[time | None]
    ends: Mapped[time | None]
    category: Mapped[str]
    location: Mapped[str]
    organizer: Mapped[str]
    details: Mapped[str]
    attendance: Mapped[int | None]
    published: Mapped[bool] = mapped_column(default=False)
    editor: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    photos: Mapped[list["ActivityPhoto"]] = relationship(
        order_by="ActivityPhoto.id", cascade="all,delete-orphan", lazy="selectin"
    )


class ActivityPhoto(Base):
    __tablename__ = "community_photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(
        ForeignKey("community_activities.id", ondelete="CASCADE"), index=True
    )
    data: Mapped[bytes] = mapped_column(deferred=True)
