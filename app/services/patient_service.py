"""Patient CRUD, search, seed, and call-log service functions."""

import logging
import re
from datetime import date, datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models import CallLog, Patient, utc_now
from app.schemas import PatientCreate, PatientUpdate, parse_dob_mmddyyyy

logger = logging.getLogger("carecloud.patient_service")


def _normalize_phone_query(phone: str) -> str:
    digits = re.sub(r"\D", "", phone.strip())
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def _parse_dob_query(dob_str: str) -> date:
    cleaned = dob_str.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValueError("date_of_birth filter must be in MM/DD/YYYY or YYYY-MM-DD format")


def seed_initial_patients(db: Session) -> None:
    """Insert 2 fictional demonstration patients if the database is empty."""
    existing_count = db.query(Patient).count()
    if existing_count > 0:
        return

    seeds = [
        Patient(
            first_name="Jane",
            last_name="Doe",
            date_of_birth=date(1988, 4, 12),
            sex="Female",
            phone_number="3055550142",
            email="jane.doe@example.com",
            address_line_1="1420 Brickell Ave",
            address_line_2="Apt 4B",
            city="Miami",
            state="FL",
            zip_code="33131",
            insurance_provider="BlueCross BlueShield",
            insurance_member_id="BCBS994821",
            preferred_language="English",
            emergency_contact_name="John Doe",
            emergency_contact_phone="3055550199",
        ),
        Patient(
            first_name="Carlos",
            last_name="Mendez",
            date_of_birth=date(1975, 11, 3),
            sex="Male",
            phone_number="4155550188",
            email="carlos.mendez@example.com",
            address_line_1="742 Valencia St",
            address_line_2=None,
            city="San Francisco",
            state="CA",
            zip_code="94110",
            insurance_provider="Aetna",
            insurance_member_id="AET771204",
            preferred_language="Spanish",
            emergency_contact_name="Elena Mendez",
            emergency_contact_phone="4155550177",
        ),
    ]
    db.add_all(seeds)
    db.commit()
    logger.info("Seeded %d demonstration patient records.", len(seeds))


def list_patients(
    db: Session,
    last_name: Optional[str] = None,
    date_of_birth: Optional[str] = None,
    phone_number: Optional[str] = None,
) -> List[Patient]:
    """Return active (non-deleted) patients matching optional filters."""
    query = db.query(Patient).filter(Patient.deleted_at.is_(None))

    if last_name and last_name.strip():
        query = query.filter(Patient.last_name.ilike(f"%{last_name.strip()}%"))

    if date_of_birth and date_of_birth.strip():
        parsed_dob = _parse_dob_query(date_of_birth)
        query = query.filter(Patient.date_of_birth == parsed_dob)

    if phone_number and phone_number.strip():
        digits = _normalize_phone_query(phone_number)
        if not digits:
            return []
        query = query.filter(Patient.phone_number == digits)

    return query.order_by(Patient.created_at.desc()).all()


def get_patient(db: Session, patient_id: str) -> Optional[Patient]:
    """Fetch a single active patient by UUID string."""
    return (
        db.query(Patient)
        .filter(Patient.patient_id == str(patient_id), Patient.deleted_at.is_(None))
        .first()
    )


def find_patient_by_phone(db: Session, phone_number: str) -> Optional[Patient]:
    """Find an active patient matching a normalized 10-digit U.S. phone number."""
    digits = _normalize_phone_query(phone_number)
    if len(digits) != 10:
        return None
    return (
        db.query(Patient)
        .filter(Patient.phone_number == digits, Patient.deleted_at.is_(None))
        .order_by(Patient.created_at.desc())
        .first()
    )


def create_patient(db: Session, payload: PatientCreate) -> Patient:
    """Persist a new validated patient record."""
    dob_date = parse_dob_mmddyyyy(payload.date_of_birth)
    patient = Patient(
        first_name=payload.first_name,
        last_name=payload.last_name,
        date_of_birth=dob_date,
        sex=payload.sex.value,
        phone_number=payload.phone_number,
        email=str(payload.email) if payload.email else None,
        address_line_1=payload.address_line_1,
        address_line_2=payload.address_line_2,
        city=payload.city,
        state=payload.state,
        zip_code=payload.zip_code,
        insurance_provider=payload.insurance_provider,
        insurance_member_id=payload.insurance_member_id,
        preferred_language=payload.preferred_language or "English",
        emergency_contact_name=payload.emergency_contact_name,
        emergency_contact_phone=payload.emergency_contact_phone,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)
    logger.info(
        "Created patient_id=%s (%s %s, phone=%s)",
        patient.patient_id,
        patient.first_name,
        patient.last_name,
        patient.phone_number,
    )
    return patient


def update_patient(db: Session, patient: Patient, payload: PatientUpdate) -> Patient:
    """Apply partial updates to an existing active patient record."""
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "date_of_birth" and value is not None:
            setattr(patient, field, parse_dob_mmddyyyy(value))
        elif field == "sex" and value is not None:
            setattr(patient, field, value.value if hasattr(value, "value") else value)
        elif field == "email" and value is not None:
            setattr(patient, field, str(value))
        else:
            setattr(patient, field, value)

    patient.updated_at = utc_now()
    db.commit()
    db.refresh(patient)
    logger.info("Updated patient_id=%s fields=%s", patient.patient_id, list(updates.keys()))
    return patient


def soft_delete_patient(db: Session, patient: Patient) -> Patient:
    """Soft-delete a patient by setting deleted_at without removing the row."""
    now = utc_now()
    patient.deleted_at = now
    patient.updated_at = now
    db.commit()
    db.refresh(patient)
    logger.info("Soft-deleted patient_id=%s", patient.patient_id)
    return patient


def save_call_log(
    db: Session,
    call_id: str,
    caller_phone: Optional[str] = None,
    patient_id: Optional[str] = None,
    status: str = "completed",
    ended_reason: Optional[str] = None,
    summary: Optional[str] = None,
    transcript: Optional[str] = None,
) -> CallLog:
    """Create or update a voice call transcript log."""
    existing = db.query(CallLog).filter(CallLog.call_id == call_id).first()
    if existing:
        if caller_phone is not None:
            existing.caller_phone = caller_phone
        if patient_id is not None:
            existing.patient_id = patient_id
        existing.status = status
        if ended_reason is not None:
            existing.ended_reason = ended_reason
        if summary is not None:
            existing.summary = summary
        if transcript is not None:
            existing.transcript = transcript
        db.commit()
        db.refresh(existing)
        return existing

    call_log = CallLog(
        call_id=call_id,
        patient_id=patient_id,
        caller_phone=caller_phone,
        status=status,
        ended_reason=ended_reason,
        summary=summary,
        transcript=transcript,
    )
    db.add(call_log)
    db.commit()
    db.refresh(call_log)
    return call_log


def list_call_logs(db: Session, limit: int = 50) -> List[CallLog]:
    """Return recent call logs ordered newest first."""
    return db.query(CallLog).order_by(CallLog.created_at.desc()).limit(limit).all()
