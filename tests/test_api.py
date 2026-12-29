"""Automated integration tests for REST API, validation, persistence, and Vapi webhooks."""

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def test_client():
    """Create an isolated temporary SQLite database per test."""
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    engine.dispose()
    Path(db_path).unlink(missing_ok=True)


VALID_PATIENT = {
    "first_name": "Elena",
    "last_name": "Vance-O'Connor",
    "date_of_birth": "07/22/1992",
    "sex": "Female",
    "phone_number": "(305) 555-0192",
    "email": "elena@example.com",
    "address_line_1": "500 Biscayne Blvd",
    "address_line_2": "Suite 12",
    "city": "Miami",
    "state": "fl",
    "zip_code": "33132-1234",
    "insurance_provider": "UnitedHealthcare",
    "insurance_member_id": "UHC998877",
    "emergency_contact_name": "Marcus Vance",
    "emergency_contact_phone": "305-555-0101",
}


def test_health_and_dashboard(test_client):
    client, _ = test_client
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"data": {"status": "healthy"}, "error": None}

    dash = client.get("/")
    assert dash.status_code == 200
    assert "CareCloud Voice AI" in dash.text


def test_create_get_update_soft_delete_patient(test_client):
    client, session_factory = test_client

    # Create
    create_res = client.post("/patients", json=VALID_PATIENT)
    assert create_res.status_code == 201
    body = create_res.json()
    assert body["error"] is None
    patient = body["data"]
    pid = patient["patient_id"]
    assert patient["first_name"] == "Elena"
    assert patient["phone_number"] == "3055550192"
    assert patient["state"] == "FL"
    assert patient["preferred_language"] == "English"

    # Retrieve by ID
    get_res = client.get(f"/patients/{pid}")
    assert get_res.status_code == 200
    assert get_res.json()["data"]["patient_id"] == pid

    # Search filters
    assert len(client.get("/patients?last_name=Vance").json()["data"]) == 1
    assert len(client.get("/patients?date_of_birth=07/22/1992").json()["data"]) == 1
    assert len(client.get("/patients?phone_number=305-555-0192").json()["data"]) == 1
    assert len(client.get("/patients?last_name=Nonexistent").json()["data"]) == 0

    # Partial update via PUT
    put_res = client.put(f"/patients/{pid}", json={"city": "Coral Gables", "preferred_language": "Spanish"})
    assert put_res.status_code == 200
    updated = put_res.json()["data"]
    assert updated["city"] == "Coral Gables"
    assert updated["preferred_language"] == "Spanish"
    assert updated["first_name"] == "Elena"

    # Persistence check in a fresh DB session
    db = session_factory()
    try:
        from app.models import Patient
        row = db.query(Patient).filter(Patient.patient_id == pid).first()
        assert row is not None
        assert row.city == "Coral Gables"
    finally:
        db.close()

    # Soft delete
    del_res = client.delete(f"/patients/{pid}")
    assert del_res.status_code == 200
    assert del_res.json()["data"]["deleted_at"] is not None

    # Excluded from active GET endpoints after soft delete
    assert client.get(f"/patients/{pid}").status_code == 404
    assert len(client.get("/patients?phone_number=3055550192").json()["data"]) == 0

    # Row still exists in DB (soft delete, not hard delete)
    db = session_factory()
    try:
        from app.models import Patient
        row = db.query(Patient).filter(Patient.patient_id == pid).first()
        assert row is not None
        assert row.deleted_at is not None
    finally:
        db.close()


@pytest.mark.parametrize(
    "field,bad_value",
    [
        ("first_name", "Jane123"),
        ("last_name", ""),
        ("date_of_birth", "01/01/2099"),
        ("date_of_birth", "1990-05-10"),
        ("sex", "UnknownGender"),
        ("phone_number", "123"),
        ("state", "XX"),
        ("zip_code", "1234"),
        ("email", "not-an-email"),
        ("insurance_member_id", "ABC 123!"),
    ],
)
def test_validation_rejects_invalid_fields(test_client, field, bad_value):
    client, _ = test_client
    payload = dict(VALID_PATIENT)
    payload[field] = bad_value
    res = client.post("/patients", json=payload)
    assert res.status_code == 422
    body = res.json()
    assert body["data"] is None
    assert body["error"] is not None


def test_vapi_webhook_end_to_end(test_client):
    client, _ = test_client

    # 1. Lookup non-existent phone
    lookup_res = client.post(
        "/api/vapi/webhook",
        json={
            "message": {
                "type": "tool-calls",
                "call": {"id": "call_001"},
                "customer": {"number": "+14155550123"},
                "toolCalls": [
                    {
                        "id": "tc_1",
                        "type": "function",
                        "function": {
                            "name": "lookup_patient_by_phone",
                            "arguments": {"phone_number": "415-555-0123"},
                        },
                    }
                ],
            }
        },
    )
    assert lookup_res.status_code == 200
    assert '"found": false' in lookup_res.json()["results"][0]["result"].lower()

    # 2. Validation failure on future DOB returns helpful re-prompt message
    bad_reg_res = client.post(
        "/api/vapi/webhook",
        json={
            "message": {
                "type": "tool-calls",
                "call": {"id": "call_001"},
                "toolCalls": [
                    {
                        "id": "tc_2",
                        "type": "function",
                        "function": {
                            "name": "register_patient",
                            "arguments": {**VALID_PATIENT, "date_of_birth": "05/10/2099"},
                        },
                    }
                ],
            }
        },
    )
    assert bad_reg_res.status_code == 200
    assert "Validation failed" in bad_reg_res.json()["results"][0]["result"]

    # 3. Successful registration via Vapi tool call
    ok_reg_res = client.post(
        "/api/vapi/webhook",
        json={
            "message": {
                "type": "tool-calls",
                "call": {"id": "call_001"},
                "customer": {"number": "+13055550192"},
                "toolCalls": [
                    {
                        "id": "tc_3",
                        "type": "function",
                        "function": {
                            "name": "register_patient",
                            "arguments": {
                                "first_name": "Liam",
                                "last_name": "Davis",
                                "date_of_birth": "1985-03-15",
                                "sex": "Male",
                                "phone_number": "3055550192",
                                "address_line_1": "100 Main St",
                                "city": "Miami",
                                "state": "FL",
                                "zip_code": "33101",
                            },
                        },
                    }
                ],
            }
        },
    )
    assert ok_reg_res.status_code == 200
    result_text = ok_reg_res.json()["results"][0]["result"]
    assert '"success": true' in result_text

    # 4. Duplicate detection on second lookup
    dup_res = client.post(
        "/api/vapi/webhook",
        json={
            "message": {
                "type": "tool-calls",
                "call": {"id": "call_002"},
                "toolCalls": [
                    {
                        "id": "tc_4",
                        "type": "function",
                        "function": {
                            "name": "lookup_patient_by_phone",
                            "arguments": {"phone_number": "(305) 555-0192"},
                        },
                    }
                ],
            }
        },
    )
    assert dup_res.status_code == 200
    dup_text = dup_res.json()["results"][0]["result"]
    assert '"found": true' in dup_text
    assert "Liam Davis" in dup_text

    # 5. End-of-call report saves transcript
    eoc_res = client.post(
        "/api/vapi/webhook",
        json={
            "message": {
                "type": "end-of-call-report",
                "call": {"id": "call_001", "endedReason": "customer-ended-call"},
                "customer": {"number": "+13055550192"},
                "summary": "Registered Liam Davis successfully.",
                "transcript": "AI: Hi!\nUser: My name is Liam Davis.",
            }
        },
    )
    assert eoc_res.status_code == 200
    calls = client.get("/calls").json()["data"]
    assert len(calls) == 1
    assert calls[0]["call_id"] == "call_001"
