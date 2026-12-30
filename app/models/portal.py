from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AdminSession(Base):
    __tablename__ = "admin_sessions"
    digest: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Alert(Base):
    __tablename__ = "complaint_alerts"
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), primary_key=True)
    state: Mapped[str] = mapped_column(default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Photo(Base):
    __tablename__ = "complaint_photos"
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), primary_key=True)
    data: Mapped[bytes]


class VolunteerRequest(Base):
    __tablename__ = "volunteer_requests"
    submission_hash: Mapped[str | None] = mapped_column(unique=True)
    payload_hash: Mapped[str | None]
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    phone: Mapped[str]
    location: Mapped[str]
    activity_type: Mapped[str]
    activity_date: Mapped[str]
    volunteers_needed: Mapped[str]
    description: Mapped[str]
    consent: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SecurityEvent(Base):
    __tablename__ = "security_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    action: Mapped[str]
    actor: Mapped[int | None]
    subject: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class SecurityPreference(Base):
    __tablename__ = "security_preferences"
    id: Mapped[int] = mapped_column(primary_key=True)
    alerts: Mapped[bool]


class ExtraPhoto(Base):
    """Slot one stays in complaint_photos for legacy URLs and reports."""

    __tablename__ = "complaint_extra_photos"
    __table_args__ = (CheckConstraint("position BETWEEN 2 AND 4", name="extra_photo_slot"),)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[bytes]


class AdminFactor(Base):
    __tablename__ = "admin_factors"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    activation_hash: Mapped[str | None]
    encrypted_seed: Mapped[str | None]
    last_step: Mapped[int | None]
    recovery_hashes: Mapped[str | None]
    challenge_hash: Mapped[str | None] = mapped_column(unique=True)
    challenge_expires: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pending_seed: Mapped[str | None]


class VolunteerLetter(Base):
    __tablename__ = "volunteer_letters"
    __table_args__ = (CheckConstraint("position BETWEEN 1 AND 4", name="volunteer_letter_slot"),)
    request_id: Mapped[int] = mapped_column(
        ForeignKey("volunteer_requests.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[bytes]
