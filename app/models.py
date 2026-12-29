"""SQLAlchemy ORM models enforcing the Patient Demographic Data Model and Call Logs."""

import uuid
from datetime import datetime, date, timezone
from sqlalchemy import Column, String, Date, DateTime, Text, ForeignKey, Index
from sqlalchemy.orm import relationship

from app.database import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Patient(Base):
    """Persistent patient demographic record with soft-delete support."""

    __tablename__ = "patients"

    patient_id = Column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
        nullable=False,
    )
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False, index=True)
    date_of_birth = Column(Date, nullable=False, index=True)
    sex = Column(String(32), nullable=False)
    phone_number = Column(String(10), nullable=False, index=True)
    email = Column(String(254), nullable=True)

    address_line_1 = Column(String(200), nullable=False)
    address_line_2 = Column(String(100), nullable=True)
    city = Column(String(100), nullable=False)
    state = Column(String(2), nullable=False)
    zip_code = Column(String(10), nullable=False)

    insurance_provider = Column(String(120), nullable=True)
    insurance_member_id = Column(String(64), nullable=True)
    preferred_language = Column(String(50), nullable=False, default="English")

    emergency_contact_name = Column(String(100), nullable=True)
    emergency_contact_phone = Column(String(10), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    deleted_at = Column(DateTime(timezone=True), nullable=True, index=True)

    call_logs = relationship("CallLog", back_populates="patient")

    __table_args__ = (
        Index("ix_patients_active_phone", "phone_number", "deleted_at"),
    )


class CallLog(Base):
    """Stores voice call transcripts and summaries linked optionally to a patient."""

    __tablename__ = "call_logs"

    call_id = Column(String(100), primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_id = Column(String(36), ForeignKey("patients.patient_id"), nullable=True)
    caller_phone = Column(String(32), nullable=True)
    status = Column(String(32), nullable=False, default="completed")
    ended_reason = Column(String(64), nullable=True)
    summary = Column(Text, nullable=True)
    transcript = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    patient = relationship("Patient", back_populates="call_logs")
