"""REST API endpoints for managing patient demographic records and call logs."""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import ApiEnvelope, CallLogOut, PatientCreate, PatientOut, PatientUpdate
from app.services import patient_service

router = APIRouter(tags=["Patients"])


@router.get(
    "/patients",
    response_model=ApiEnvelope[list[PatientOut]],
    status_code=status.HTTP_200_OK,
    summary="List active patients with optional filters",
)
def list_patients(
    last_name: Optional[str] = Query(default=None, description="Filter by last name (case-insensitive)"),
    date_of_birth: Optional[str] = Query(default=None, description="Filter by DOB (MM/DD/YYYY)"),
    phone_number: Optional[str] = Query(default=None, description="Filter by 10-digit U.S. phone number"),
    db: Session = Depends(get_db),
):
    try:
        patients = patient_service.list_patients(
            db,
            last_name=last_name,
            date_of_birth=date_of_birth,
            phone_number=phone_number,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return ApiEnvelope(
        data=[PatientOut.model_validate(p) for p in patients],
        error=None,
    )


@router.get(
    "/patients/{patient_id}",
    response_model=ApiEnvelope[PatientOut],
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single patient by patient_id (UUID)",
)
def get_patient(patient_id: UUID, db: Session = Depends(get_db)):
    patient = patient_service.get_patient(db, str(patient_id))
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    return ApiEnvelope(data=PatientOut.model_validate(patient), error=None)


@router.post(
    "/patients",
    response_model=ApiEnvelope[PatientOut],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new patient record",
)
def create_patient(payload: PatientCreate, db: Session = Depends(get_db)):
    patient = patient_service.create_patient(db, payload)
    return ApiEnvelope(data=PatientOut.model_validate(patient), error=None)


@router.put(
    "/patients/{patient_id}",
    response_model=ApiEnvelope[PatientOut],
    status_code=status.HTTP_200_OK,
    summary="Update an existing patient record (partial updates allowed)",
)
def update_patient(patient_id: UUID, payload: PatientUpdate, db: Session = Depends(get_db)):
    patient = patient_service.get_patient(db, str(patient_id))
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    updated = patient_service.update_patient(db, patient, payload)
    return ApiEnvelope(data=PatientOut.model_validate(updated), error=None)


@router.delete(
    "/patients/{patient_id}",
    response_model=ApiEnvelope[dict],
    status_code=status.HTTP_200_OK,
    summary="Soft-delete a patient record (sets deleted_at timestamp)",
)
def delete_patient(patient_id: UUID, db: Session = Depends(get_db)):
    patient = patient_service.get_patient(db, str(patient_id))
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    deleted = patient_service.soft_delete_patient(db, patient)
    return ApiEnvelope(
        data={
            "patient_id": deleted.patient_id,
            "deleted_at": deleted.deleted_at.isoformat() if deleted.deleted_at else None,
        },
        error=None,
    )


@router.get(
    "/calls",
    response_model=ApiEnvelope[list[CallLogOut]],
    status_code=status.HTTP_200_OK,
    summary="List recent voice AI call logs and transcripts",
)
def list_calls(db: Session = Depends(get_db)):
    calls = patient_service.list_call_logs(db)
    return ApiEnvelope(
        data=[CallLogOut.model_validate(c) for c in calls],
        error=None,
    )
