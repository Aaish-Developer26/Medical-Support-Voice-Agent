"""Pydantic schemas and strict server-side validation for patient demographics."""

import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Generic, Optional, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

T = TypeVar("T")

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC",
}

NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z' -]{0,49}$")
ZIP_PATTERN = re.compile(r"^\d{5}(-\d{4})?$")
ALPHANUM_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]+$")


class SexEnum(str, Enum):
    MALE = "Male"
    FEMALE = "Female"
    OTHER = "Other"
    DECLINE = "Decline to Answer"


def normalize_sex(value: Any) -> SexEnum:
    """Normalize common voice/text variants of sex into the allowed SexEnum."""
    if isinstance(value, SexEnum):
        return value
    if not isinstance(value, str):
        raise ValueError("sex must be one of: Male, Female, Other, Decline to Answer")
    cleaned = value.strip().lower()
    mapping = {
        "male": SexEnum.MALE,
        "m": SexEnum.MALE,
        "female": SexEnum.FEMALE,
        "f": SexEnum.FEMALE,
        "other": SexEnum.OTHER,
        "decline to answer": SexEnum.DECLINE,
        "decline": SexEnum.DECLINE,
        "prefer not to say": SexEnum.DECLINE,
    }
    if cleaned not in mapping:
        raise ValueError("sex must be one of: Male, Female, Other, Decline to Answer")
    return mapping[cleaned]


def validate_name(value: str, field_label: str) -> str:
    """Validate 1-50 char alphabetic name allowing hyphens and apostrophes."""
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 50:
        raise ValueError(f"{field_label} must be between 1 and 50 characters")
    if not NAME_PATTERN.match(cleaned):
        raise ValueError(
            f"{field_label} must start with a letter and contain only letters, hyphens, apostrophes, or spaces"
        )
    return cleaned


def validate_us_phone(value: str, field_label: str = "phone_number") -> str:
    """Normalize and validate a 10-digit U.S. phone number."""
    digits = re.sub(r"\D", "", value.strip())
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        raise ValueError(f"{field_label} must be a valid 10-digit U.S. phone number")
    return digits


def parse_dob_mmddyyyy(value: Any) -> date:
    """Parse MM/DD/YYYY date string (or date object) and ensure it is not in the future."""
    if isinstance(value, datetime):
        parsed = value.date()
    elif isinstance(value, date):
        parsed = value
    elif isinstance(value, str):
        cleaned = value.strip()
        try:
            parsed = datetime.strptime(cleaned, "%m/%d/%Y").date()
        except ValueError as exc:
            raise ValueError("date_of_birth must be a valid date in MM/DD/YYYY format") from exc
    else:
        raise ValueError("date_of_birth must be in MM/DD/YYYY format")

    today = date.today()
    if parsed > today:
        raise ValueError("date_of_birth cannot be in the future")
    if parsed.year < 1900:
        raise ValueError("date_of_birth year must be 1900 or later")
    return parsed


def format_dob_mmddyyyy(value: date) -> str:
    """Format a date object as MM/DD/YYYY."""
    return value.strftime("%m/%d/%Y")


def validate_us_state(value: str) -> str:
    """Validate and uppercase a 2-letter U.S. state abbreviation."""
    cleaned = value.strip().upper()
    if cleaned not in US_STATES:
        raise ValueError("state must be a valid 2-letter U.S. state abbreviation (e.g., FL, NY, CA)")
    return cleaned


def validate_zip_code(value: str) -> str:
    """Validate U.S. 5-digit or ZIP+4 postal code."""
    cleaned = value.strip()
    if not ZIP_PATTERN.match(cleaned):
        raise ValueError("zip_code must be a valid 5-digit or ZIP+4 U.S. postal code (e.g., 33101 or 33101-1234)")
    return cleaned


def clean_optional_str(value: Optional[str]) -> Optional[str]:
    """Convert blank strings to None."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


class PatientBase(BaseModel):
    first_name: str = Field(..., description="Patient first name (1-50 alphabetic chars)")
    last_name: str = Field(..., description="Patient last name (1-50 alphabetic chars)")
    date_of_birth: str = Field(..., description="Date of birth in MM/DD/YYYY format")
    sex: SexEnum = Field(..., description="Male, Female, Other, or Decline to Answer")
    phone_number: str = Field(..., description="Valid 10-digit U.S. phone number")
    email: Optional[EmailStr] = Field(default=None, description="Optional email address")

    address_line_1: str = Field(..., min_length=1, max_length=200, description="Street address")
    address_line_2: Optional[str] = Field(default=None, max_length=100, description="Apt/Suite/Unit")
    city: str = Field(..., min_length=1, max_length=100, description="City")
    state: str = Field(..., description="2-letter U.S. state abbreviation")
    zip_code: str = Field(..., description="5-digit or ZIP+4 U.S. postal code")

    insurance_provider: Optional[str] = Field(default=None, max_length=120)
    insurance_member_id: Optional[str] = Field(default=None, max_length=64)
    preferred_language: str = Field(default="English", max_length=50)

    emergency_contact_name: Optional[str] = Field(default=None, max_length=100)
    emergency_contact_phone: Optional[str] = Field(default=None)

    @field_validator("first_name")
    @classmethod
    def check_first_name(cls, v: str) -> str:
        return validate_name(v, "first_name")

    @field_validator("last_name")
    @classmethod
    def check_last_name(cls, v: str) -> str:
        return validate_name(v, "last_name")

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def check_dob(cls, v: Any) -> str:
        parsed = parse_dob_mmddyyyy(v)
        return format_dob_mmddyyyy(parsed)

    @field_validator("sex", mode="before")
    @classmethod
    def check_sex(cls, v: Any) -> SexEnum:
        return normalize_sex(v)

    @field_validator("phone_number")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return validate_us_phone(v, "phone_number")

    @field_validator("email", mode="before")
    @classmethod
    def check_email(cls, v: Any) -> Optional[str]:
        if isinstance(v, str):
            return clean_optional_str(v)
        return v

    @field_validator("address_line_1", "city")
    @classmethod
    def check_non_empty_text(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("address_line_2", "insurance_provider", "emergency_contact_name", mode="before")
    @classmethod
    def check_optional_text(cls, v: Any) -> Optional[str]:
        if isinstance(v, str):
            return clean_optional_str(v)
        return v

    @field_validator("state")
    @classmethod
    def check_state(cls, v: str) -> str:
        return validate_us_state(v)

    @field_validator("zip_code")
    @classmethod
    def check_zip(cls, v: str) -> str:
        return validate_zip_code(v)

    @field_validator("insurance_member_id", mode="before")
    @classmethod
    def check_member_id(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            return None
        if not ALPHANUM_ID_PATTERN.match(cleaned):
            raise ValueError("insurance_member_id must be alphanumeric (hyphens allowed)")
        return cleaned

    @field_validator("preferred_language", mode="before")
    @classmethod
    def check_language(cls, v: Any) -> str:
        if v is None:
            return "English"
        cleaned = str(v).strip()
        return cleaned if cleaned else "English"

    @field_validator("emergency_contact_phone", mode="before")
    @classmethod
    def check_emergency_phone(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            return None
        return validate_us_phone(cleaned, "emergency_contact_phone")


class PatientCreate(PatientBase):
    """Schema for creating a new patient."""
    pass


class PatientUpdate(BaseModel):
    """Schema for partial updates (PUT /patients/:id)."""

    first_name: Optional[str] = None
    last_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    sex: Optional[SexEnum] = None
    phone_number: Optional[str] = None
    email: Optional[EmailStr] = None

    address_line_1: Optional[str] = Field(default=None, min_length=1, max_length=200)
    address_line_2: Optional[str] = Field(default=None, max_length=100)
    city: Optional[str] = Field(default=None, min_length=1, max_length=100)
    state: Optional[str] = None
    zip_code: Optional[str] = None

    insurance_provider: Optional[str] = Field(default=None, max_length=120)
    insurance_member_id: Optional[str] = Field(default=None, max_length=64)
    preferred_language: Optional[str] = Field(default=None, max_length=50)

    emergency_contact_name: Optional[str] = Field(default=None, max_length=100)
    emergency_contact_phone: Optional[str] = None

    @field_validator("first_name")
    @classmethod
    def check_first_name(cls, v: Optional[str]) -> Optional[str]:
        return validate_name(v, "first_name") if v is not None else None

    @field_validator("last_name")
    @classmethod
    def check_last_name(cls, v: Optional[str]) -> Optional[str]:
        return validate_name(v, "last_name") if v is not None else None

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def check_dob(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return format_dob_mmddyyyy(parse_dob_mmddyyyy(v))

    @field_validator("sex", mode="before")
    @classmethod
    def check_sex(cls, v: Any) -> Optional[SexEnum]:
        return normalize_sex(v) if v is not None else None

    @field_validator("phone_number")
    @classmethod
    def check_phone(cls, v: Optional[str]) -> Optional[str]:
        return validate_us_phone(v, "phone_number") if v is not None else None

    @field_validator("email", mode="before")
    @classmethod
    def check_email(cls, v: Any) -> Optional[str]:
        if isinstance(v, str):
            return clean_optional_str(v)
        return v

    @field_validator("address_line_1", "city")
    @classmethod
    def check_non_empty_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned

    @field_validator("address_line_2", "insurance_provider", "emergency_contact_name", mode="before")
    @classmethod
    def check_optional_text(cls, v: Any) -> Optional[str]:
        if isinstance(v, str):
            return clean_optional_str(v)
        return v

    @field_validator("state")
    @classmethod
    def check_state(cls, v: Optional[str]) -> Optional[str]:
        return validate_us_state(v) if v is not None else None

    @field_validator("zip_code")
    @classmethod
    def check_zip(cls, v: Optional[str]) -> Optional[str]:
        return validate_zip_code(v) if v is not None else None

    @field_validator("insurance_member_id", mode="before")
    @classmethod
    def check_member_id(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            return None
        if not ALPHANUM_ID_PATTERN.match(cleaned):
            raise ValueError("insurance_member_id must be alphanumeric (hyphens allowed)")
        return cleaned

    @field_validator("preferred_language", mode="before")
    @classmethod
    def check_language(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        return cleaned if cleaned else "English"

    @field_validator("emergency_contact_phone", mode="before")
    @classmethod
    def check_emergency_phone(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            return None
        return validate_us_phone(cleaned, "emergency_contact_phone")


class PatientOut(BaseModel):
    """Serialized patient record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    patient_id: UUID
    first_name: str
    last_name: str
    date_of_birth: str
    sex: str
    phone_number: str
    email: Optional[str] = None
    address_line_1: str
    address_line_2: Optional[str] = None
    city: str
    state: str
    zip_code: str
    insurance_provider: Optional[str] = None
    insurance_member_id: Optional[str] = None
    preferred_language: str
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None

    @field_validator("date_of_birth", mode="before")
    @classmethod
    def serialize_dob(cls, v: Any) -> str:
        if isinstance(v, (date, datetime)):
            return v.strftime("%m/%d/%Y")
        return str(v)


class CallLogOut(BaseModel):
    """Serialized call transcript log."""

    model_config = ConfigDict(from_attributes=True)

    call_id: str
    patient_id: Optional[str] = None
    caller_phone: Optional[str] = None
    status: str
    ended_reason: Optional[str] = None
    summary: Optional[str] = None
    transcript: Optional[str] = None
    created_at: datetime


class ApiEnvelope(BaseModel, Generic[T]):
    """Consistent API response envelope: { 'data': ..., 'error': null }."""

    data: Optional[T] = None
    error: Optional[Any] = None
