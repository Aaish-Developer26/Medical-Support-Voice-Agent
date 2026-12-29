# CareCloud Voice AI — Patient Registration System

A conversational Voice AI Patient Registration system built with **FastAPI**, **SQLAlchemy** (**SQLite** locally / **PostgreSQL** in production), a lightweight **Web Dashboard**, and **Vapi.ai** for real-time U.S. phone call intake.

---

## Live Demo Details
- **US Phone Number:** `+19842991466` (`+1 (984) 299-1466`)
- **API Base URL:** `https://carecloud-voice-registration-a4ct.onrender.com`
- **Dashboard URL:** `https://carecloud-voice-registration-a4ct.onrender.com/`
- **API Docs (Swagger):** `https://carecloud-voice-registration-a4ct.onrender.com/docs`

---

## Architecture

```text
Phone Call (Caller)
       │
       ▼
Vapi.ai Voice Agent (Deepgram STT + LLM + 11Labs/Cartesia TTS)
       │  (tool-calls & end-of-call-report via HTTPS Webhook)
       ▼
FastAPI Backend (REST API + Webhook + Dashboard UI)
       │  (Shared Patient Service Layer + Pydantic Validation)
       ▼
Persistent Database (SQLite locally / PostgreSQL via DATABASE_URL)
```

### Separation of Concerns
- `app/config.py`: Environment variable loading (`DATABASE_URL`, `PORT`, `VAPI_WEBHOOK_SECRET`).
- `app/database.py`: SQLAlchemy engine, session lifecycle, and DB dependency injection.
- `app/models.py`: ORM tables (`patients` with UUID PK + soft-delete `deleted_at`, and `call_logs` for call transcripts).
- `app/schemas.py`: Strict server-side Pydantic v2 validation for all 19 patient demographic fields and the `{ "data": ..., "error": ... }` envelope.
- `app/services/patient_service.py`: Shared business logic invoked by both REST endpoints and voice agent webhooks, plus startup demo seeding.
- `app/routers/patients.py`: RESTful endpoints (`GET/POST/PUT/DELETE /patients`, `GET /calls`).
- `app/routers/vapi_webhook.py`: Vapi `tool-calls` (`lookup_patient_by_phone`, `register_patient`, `update_patient`, `schedule_appointment`) and `end-of-call-report` logging.
- `app/voice_agent/prompt.py`: Documented conversational system prompt & Vapi tool schemas.
- `app/static/index.html`: Zero-build, responsive Dashboard UI served at `/`.

---

## Tech Stack Justification
- **Python 3.10 + FastAPI:** Rapid development, automatic OpenAPI docs (`/docs`), strict Pydantic v2 validation, and async webhook support.
- **SQLAlchemy + SQLite (default) / PostgreSQL:** Zero-setup persistence locally on Windows (`patients.db`), with instant upgrade to free cloud Postgres (e.g., Neon or Supabase) simply by setting `DATABASE_URL`.
- **Vapi.ai (Free Tier):** Abstracts telephony, STT, and TTS with a free dialable U.S. phone number and starter credits, letting us focus on conversational prompt engineering, tool calling, and server-side reliability.
- **Single-File HTML/CSS/JS Dashboard:** Avoids unnecessary Node/React build complexity while providing live search, patient details, CRUD, and voice call transcript inspection.

---

## Local Setup (Windows / Python 3.10.10)

1. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```

3. **Run the server locally:**
   ```powershell
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
   - Dashboard: http://localhost:8000/
   - Swagger Docs: http://localhost:8000/docs
   - Health Check: http://localhost:8000/health

4. **Run automated tests:**
   ```powershell
   pytest -v
   ```

---

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `DATABASE_URL` | No | `sqlite:///./patients.db` | SQLite path or PostgreSQL connection string |
| `HOST` | No | `0.0.0.0` | Bind host |
| `PORT` | No | `8000` | Server port |
| `LOG_LEVEL` | No | `INFO` | Logging verbosity (`INFO`, `DEBUG`) |
| `VAPI_WEBHOOK_SECRET` | No | `""` | Optional secret verified against `X-Vapi-Secret` header |
| `VAPI_API_KEY` | No | `""` | Only used by `scripts/setup_vapi.py` for automated assistant creation |
| `PUBLIC_BASE_URL` | No | `""` | Public HTTPS URL for `scripts/setup_vapi.py` |

---

## REST API Reference

All REST endpoints return `{ "data": ..., "error": null }` on success and `{ "data": null, "error": "..." }` on error.

- `GET /patients` — List active patients. Optional filters: `?last_name=`, `?date_of_birth=MM/DD/YYYY`, `?phone_number=`.
- `GET /patients/{patient_id}` — Retrieve a single active patient by UUID.
- `POST /patients` — Create a new patient (`201 Created`).
- `PUT /patients/{patient_id}` — Partial update of an existing patient (`200 OK`).
- `DELETE /patients/{patient_id}` — Soft-delete (`deleted_at` UTC timestamp; row remains in DB).
- `GET /calls` — View saved voice call transcripts & summaries.

---

## Voice Agent & Free Deployment Guide

### 1. Free Hosting Options (Choose One)
- **Option A (100% Free Cloud — Recommended):**
  - **Database:** [Neon](https://neon.tech) or [Supabase](https://supabase.com) Free Tier PostgreSQL -> copy `DATABASE_URL`.
  - **Backend + Dashboard:** [Render](https://render.com) Free Web Service or [Koyeb](https://www.koyeb.com) Free Tier:
    - Build Command: `pip install -r requirements.txt`
    - Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
    - Note: Render free web services spin down after 15 min of inactivity (~30s cold start). Keep it warm with a free uptime monitor (e.g., UptimeRobot pinging `/health` every 5 min) or use Koyeb/ngrok during review.
- **Option B (Instant Local Tunnel — Zero Cloud Setup):**
  - Run `uvicorn app.main:app --host 0.0.0.0 --port 8000` locally and expose it with `ngrok http 8000` or `cloudflared tunnel --url http://localhost:8000`.

### 2. Free Voice AI + US Phone Number (Vapi.ai)
1. Create a free account at [Vapi.ai](https://vapi.ai) (includes starter credits + free Vapi-managed US phone numbers).
2. Create an Assistant either:
   - **Via Script:** Set `VAPI_API_KEY` and `PUBLIC_BASE_URL` in `.env`, then run:
     ```powershell
     python scripts/setup_vapi.py --create --base-url https://your-public-url
     ```
   - **Via Vapi Dashboard:** Copy `FIRST_MESSAGE` and `SYSTEM_PROMPT` from `app/voice_agent/prompt.py`, set Server URL to `https://your-public-url/api/vapi/webhook`, enable `tool-calls` and `end-of-call-report`, and add the 4 tools (`lookup_patient_by_phone`, `register_patient`, `update_patient`, `schedule_appointment`).
3. Go to **Phone Numbers -> Buy/Get Free Number -> Select a US Area Code**, and assign your Assistant as the **Inbound Assistant**.

---

## Trade-Offs, Limitations & Next Steps
- **SQLite vs. PostgreSQL:** SQLite is used locally for zero-friction setup; on ephemeral free cloud containers, `DATABASE_URL` should point to Neon/Supabase PostgreSQL so records survive container restarts/redeploys.
- **Authentication:** No API auth is enforced on `/patients` or the Dashboard so reviewers can inspect endpoints directly (per assessment instructions); `VAPI_WEBHOOK_SECRET` is supported for webhook verification.
- **Next Steps for Production:** Add JWT/OAuth2 auth for dashboard & REST API, HIPAA BAA-compliant telephony/DB hosting, Alembic database migrations, and automated E2E voice simulation tests.
