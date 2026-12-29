"""Vapi Voice AI webhook endpoint bridging telephony tool calls to the patient service."""

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.schemas import PatientCreate, PatientOut, PatientUpdate
from app.services import patient_service

logger = logging.getLogger("carecloud.vapi_webhook")
router = APIRouter(tags=["Voice Agent Webhook"])


def _normalize_llm_dob(raw_dob: Any) -> Any:
    """Allow LLMs that emit YYYY-MM-DD to normalize cleanly to MM/DD/YYYY before validation."""
    if isinstance(raw_dob, str):
        cleaned = raw_dob.strip()
        try:
            parsed = datetime.strptime(cleaned, "%Y-%m-%d")
            return parsed.strftime("%m/%d/%Y")
        except ValueError:
            pass
    return raw_dob


def _format_validation_error(exc: ValidationError) -> str:
    """Convert Pydantic ValidationError into a concise prompt for the voice agent."""
    messages = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", [])) or "field"
        msg = err.get("msg", "Invalid value")
        messages.append(f"{loc}: {msg}")
    return (
        "Validation failed — please apologize briefly and re-prompt the caller specifically for: "
        + "; ".join(messages)
    )


def _parse_arguments(raw_args: Any) -> Dict[str, Any]:
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            parsed = json.loads(raw_args)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def _execute_tool(name: str, args: Dict[str, Any], db: Session, caller_phone: Optional[str]) -> str:
    """Execute a voice agent tool call against the shared patient service layer."""
    if name == "lookup_patient_by_phone":
        phone = args.get("phone_number") or caller_phone or ""
        if not phone:
            return json.dumps({"found": False, "message": "No phone number provided to look up."})
        patient = patient_service.find_patient_by_phone(db, str(phone))
        if not patient:
            return json.dumps({
                "found": False,
                "message": "No existing patient record found for this phone number. Proceed with registering a new patient.",
            })
        return json.dumps({
            "found": True,
            "patient_id": patient.patient_id,
            "first_name": patient.first_name,
            "last_name": patient.last_name,
            "date_of_birth": patient.date_of_birth.strftime("%m/%d/%Y"),
            "phone_number": patient.phone_number,
            "message": (
                f"Existing record found for {patient.first_name} {patient.last_name}. "
                f"Say: 'It looks like we already have a record for {patient.first_name} {patient.last_name}. "
                f"Would you like to update your information instead?'"
            ),
        })

    if name == "register_patient":
        clean_args = dict(args)
        if "date_of_birth" in clean_args:
            clean_args["date_of_birth"] = _normalize_llm_dob(clean_args["date_of_birth"])
        if not clean_args.get("phone_number") and caller_phone:
            clean_args["phone_number"] = caller_phone

        try:
            payload = PatientCreate(**clean_args)
        except ValidationError as exc:
            error_msg = _format_validation_error(exc)
            logger.warning("Voice registration validation error: %s | payload=%s", error_msg, clean_args)
            return error_msg

        try:
            patient = patient_service.create_patient(db, payload)
        except Exception as exc:
            logger.exception("Database write failed during voice registration: %s", exc)
            return (
                "Database error: unable to save the patient record right now. "
                "Apologize to the caller and let them know we could not complete saving their registration due to a technical issue."
            )

        serialized = PatientOut.model_validate(patient).model_dump(mode="json")
        logger.info("VOICE AGENT REGISTERED PATIENT: %s", json.dumps(serialized))
        return json.dumps({
            "success": True,
            "patient_id": patient.patient_id,
            "first_name": patient.first_name,
            "message": (
                f"Patient {patient.first_name} {patient.last_name} registered successfully (ID: {patient.patient_id}). "
                f"Confirm registration briefly (e.g., \"You're all set, {patient.first_name}.\") and end gracefully unless they want optional help."
            ),
        })

    if name == "update_patient":
        clean_args = dict(args)
        patient_id = clean_args.pop("patient_id", None)
        lookup_phone = clean_args.get("phone_number") or caller_phone

        patient = None
        if patient_id:
            patient = patient_service.get_patient(db, str(patient_id))
        elif lookup_phone:
            patient = patient_service.find_patient_by_phone(db, str(lookup_phone))

        if not patient:
            return "Patient record not found. Ask the caller to verify their phone number or register as a new patient."

        if "date_of_birth" in clean_args and clean_args["date_of_birth"] is not None:
            clean_args["date_of_birth"] = _normalize_llm_dob(clean_args["date_of_birth"])

        try:
            payload = PatientUpdate(**clean_args)
        except ValidationError as exc:
            error_msg = _format_validation_error(exc)
            logger.warning("Voice update validation error: %s | payload=%s", error_msg, clean_args)
            return error_msg

        try:
            updated = patient_service.update_patient(db, patient, payload)
        except Exception as exc:
            logger.exception("Database update failed during voice call: %s", exc)
            return (
                "Database error: unable to update the patient record right now. "
                "Apologize to the caller and let them know there was a technical issue."
            )

        serialized = PatientOut.model_validate(updated).model_dump(mode="json")
        logger.info("VOICE AGENT UPDATED PATIENT: %s", json.dumps(serialized))
        return json.dumps({
            "success": True,
            "patient_id": updated.patient_id,
            "first_name": updated.first_name,
            "message": f"Updated record for {updated.first_name} {updated.last_name}. Confirm the update and wrap up gracefully.",
        })

    if name == "schedule_appointment":
        preferred_day = args.get("preferred_day", "next available weekday")
        preferred_time = args.get("preferred_time", "10:00 AM")
        reason = args.get("reason", "New Patient Intake")
        confirmation_code = f"APT-{str(uuid.uuid4())[:6].upper()}"
        logger.info(
            "VOICE AGENT MOCK APPOINTMENT: code=%s day=%s time=%s reason=%s",
            confirmation_code,
            preferred_day,
            preferred_time,
            reason,
        )
        return json.dumps({
            "scheduled": True,
            "confirmation_code": confirmation_code,
            "appointment": f"{preferred_day} at {preferred_time}",
            "reason": reason,
            "message": (
                f"Appointment provisionally scheduled for {preferred_day} at {preferred_time} "
                f"(Confirmation {confirmation_code}). Confirm this to the caller."
            ),
        })

    return f"Unknown tool '{name}'."


@router.post("/api/vapi/webhook", status_code=status.HTTP_200_OK)
@router.post("/vapi/webhook", status_code=status.HTTP_200_OK, include_in_schema=False)
async def handle_vapi_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_vapi_secret: Optional[str] = Header(default=None),
):
    """Receive Vapi Server URL events: tool-calls, legacy function-call, and end-of-call-report."""
    settings = get_settings()
    if settings.vapi_webhook_secret and x_vapi_secret != settings.vapi_webhook_secret:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Vapi webhook secret")

    body = await request.json()
    message = body.get("message", {}) if isinstance(body, dict) else {}
    msg_type = message.get("type")

    call_info = message.get("call", {}) or {}
    call_id = call_info.get("id") or str(uuid.uuid4())
    customer_info = message.get("customer", {}) or call_info.get("customer", {}) or {}
    caller_phone = customer_info.get("number")

    # Modern Vapi tool-calls format
    if msg_type == "tool-calls":
        tool_calls = (
            message.get("toolCalls")
            or message.get("toolCallList")
            or []
        )
        results = []
        for tc in tool_calls:
            tc_id = tc.get("id", "")
            fn = tc.get("function", {}) or {}
            fn_name = fn.get("name", "")
            fn_args = _parse_arguments(fn.get("arguments"))
            result_str = _execute_tool(fn_name, fn_args, db, caller_phone)
            results.append({"toolCallId": tc_id, "result": result_str})
        return {"results": results}

    # Legacy Vapi function-call format
    if msg_type == "function-call":
        fn = message.get("functionCall", {}) or {}
        fn_name = fn.get("name", "")
        fn_args = _parse_arguments(fn.get("parameters"))
        result_str = _execute_tool(fn_name, fn_args, db, caller_phone)
        return {"result": result_str}

    # End-of-call telemetry & transcript logging
    if msg_type == "end-of-call-report":
        transcript = message.get("transcript")
        summary = message.get("summary")
        ended_reason = message.get("endedReason") or call_info.get("endedReason")
        matched_patient = (
            patient_service.find_patient_by_phone(db, caller_phone)
            if caller_phone
            else None
        )
        patient_service.save_call_log(
            db=db,
            call_id=call_id,
            caller_phone=caller_phone,
            patient_id=matched_patient.patient_id if matched_patient else None,
            status="completed",
            ended_reason=ended_reason,
            summary=summary,
            transcript=transcript,
        )
        logger.info(
            "END OF CALL REPORT call_id=%s caller=%s ended_reason=%s summary=%s\nTRANSCRIPT:\n%s",
            call_id,
            caller_phone,
            ended_reason,
            summary,
            transcript,
        )
        return {"status": "logged"}

    logger.debug("Received Vapi event type=%s call_id=%s", msg_type, call_id)
    return {"status": "ok"}
