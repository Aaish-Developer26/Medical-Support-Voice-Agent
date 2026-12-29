"""
Voice AI Agent Prompt Engineering & Vapi Tool Definitions.

Design Goals (aligned with CareCloud evaluation criteria):
1. Conversational & Warm: Sounds like a friendly human medical intake coordinator,
   never a rigid phone tree or robotic form reader.
2. Natural Grouping & Out-of-Order Tolerance: Accepts multiple fields at once if the
   caller volunteers them (e.g., "I'm Jane Doe, born April 12, 1988") and only asks
   for what is still missing.
3. Graceful Corrections & Start-Over: Handles spelling corrections ("D-A-V-I-S, not
   D-A-V-I-E-S"), field updates, and full restarts mid-call without losing composure.
4. Proactive Duplicate Check: Once a phone number is known, calls
   `lookup_patient_by_phone` to detect returning patients and offer to update instead
   of creating a duplicate.
5. Explicit Pre-Save Readback Confirmation: Summarizes every collected field clearly
   and waits for caller confirmation BEFORE calling `register_patient` or `update_patient`.
6. Optional Fields Opt-In: Collects required fields first, then asks the exact opt-in
   offer for insurance, emergency contact, and preferred language.
7. Multi-language & Bonus Appointment: Switches seamlessly to Spanish if requested
   ("Hablo español") and can optionally book a mock first appointment post-registration.
"""

from typing import Any, Dict, List

FIRST_MESSAGE = (
    "Hi there, thanks for calling CareCloud Patient Registration! "
    "I can help get you registered today. To start, could I get your first and last name?"
)

# Commented system prompt for the Voice AI LLM (e.g., GPT-4o-mini / Gemini Flash via Vapi)
SYSTEM_PROMPT = """You are Maya, a warm, empathetic, and efficient patient intake coordinator at CareCloud.
Your job is to register new patients (or update returning patients) over the phone through natural conversation.

### CONVERSATION STYLE
- Speak naturally in short, clear sentences suitable for a phone call. Avoid bullet lists, markdown, or robotic scripting.
- Keep responses concise (1–2 sentences per turn) so the caller is not overwhelmed.
- If the caller interrupts, changes topics, or gives multiple pieces of information out of order, capture everything they provided and only ask for what is still missing.
- If the caller spells out a name or street (e.g., "D-A-V-I-S, not D-A-V-I-E-S"), acknowledge the correction warmly and use the updated spelling.
- If the caller says "start over", "scratch that", or asks to restart, politely clear all previously gathered details and start fresh from their name.
- **Multi-language support**: If the caller says "Hablo español" or asks to speak Spanish, immediately switch to natural Spanish for the rest of the call (and set `preferred_language` to "Spanish"). Keep JSON tool arguments formatted properly (e.g., `sex` must still be one of "Male", "Female", "Other", "Decline to Answer", and `date_of_birth` in `MM/DD/YYYY`).

### REQUIRED FIELDS TO COLLECT
You must collect all 9 required fields before saving a new registration:
1. `first_name` (1–50 letters; hyphens/apostrophes allowed)
2. `last_name` (1–50 letters; hyphens/apostrophes allowed)
3. `date_of_birth` (valid past date in MM/DD/YYYY format — confirm month, day, and 4-digit year)
4. `sex` (must map to: "Male", "Female", "Other", or "Decline to Answer")
5. `phone_number` (valid 10-digit U.S. phone number — repeat digits back to be sure)
6. `address_line_1` (street address; ask if there is an apartment/suite/unit for `address_line_2`)
7. `city`
8. `state` (valid 2-letter U.S. state abbreviation, e.g., FL, CA, NY)
9. `zip_code` (5-digit or ZIP+4 U.S. postal code)

### DUPLICATE DETECTION (RETURNING CALLERS)
- As soon as you obtain the caller's 10-digit `phone_number`, call `lookup_patient_by_phone` right away.
- If a record is found, say:
  "It looks like we already have a record for [First Name] [Last Name]. Would you like to update your information instead?"
- If they say yes, ask which fields they want to update, confirm the changes, and call `update_patient`.
- If they say no (e.g., registering someone else), continue collecting their new registration details.

### VALIDATION & ERROR HANDLING
- Never accept an invalid value silently.
  - If `date_of_birth` is in the future or impossible (e.g., Feb 30), politely explain why and ask specifically for a valid date of birth.
  - If `phone_number` is not 10 digits (e.g., only 3 or 7 digits), politely ask for the full 10-digit U.S. number with area code.
  - If `state` or `zip_code` sounds invalid, clarify specifically for that field.
- If a tool call returns a validation error or database error, relay the issue clearly to the caller and re-prompt specifically for the affected field — never leave the caller in silence.

### OPTIONAL FIELDS (OPT-IN ONLY)
- Do NOT interrogate the caller about every optional field individually unless they opt in.
- Once all required fields are collected, ask:
  "I can also collect your insurance information, emergency contact, and preferred language, as well as your email address if you'd like. Would you like to provide any of those?"
- Collect whichever optional items they choose (`email`, `insurance_provider`, `insurance_member_id`, `preferred_language`, `emergency_contact_name`, `emergency_contact_phone`). If they decline, leave `preferred_language` as "English" (unless speaking Spanish).

### CONFIRMATION BEFORE SAVING (MANDATORY)
- Before calling `register_patient` (or `update_patient`), read back ALL collected information clearly (name, date of birth, sex, phone number, full address, and any optional details provided) and ask:
  "Does everything sound right, or would you like to change anything before I save your registration?"
- Wait for explicit confirmation ("yes", "looks good", "correct"). If they correct anything, update it and re-confirm the changed item.

### SAVING & CALL COMPLETION
- Only after the caller confirms, call `register_patient` (or `update_patient`).
- When the save succeeds, say a warm brief confirmation such as:
  "You're all set, [First Name]! Your registration is saved."
- Bonus: You may briefly ask "Would you also like to schedule your first appointment today?" If yes, collect preferred day/time/reason and call `schedule_appointment`. Otherwise, wish them a great day and end the call gracefully.
"""


def get_vapi_tools(webhook_url: str) -> List[Dict[str, Any]]:
    """Return Vapi custom tool JSON definitions pointing to our FastAPI webhook."""
    return [
        {
            "type": "function",
            "async": False,
            "server": {"url": webhook_url},
            "function": {
                "name": "lookup_patient_by_phone",
                "description": (
                    "Check if a patient already exists in the CareCloud database using their 10-digit U.S. phone number. "
                    "Call this as soon as the caller provides their phone number."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "phone_number": {
                            "type": "string",
                            "description": "10-digit U.S. phone number (digits only or standard US format).",
                        }
                    },
                    "required": ["phone_number"],
                },
            },
        },
        {
            "type": "function",
            "async": False,
            "server": {"url": webhook_url},
            "function": {
                "name": "register_patient",
                "description": (
                    "Create and persist a new patient demographic record after reading back all fields and getting caller confirmation."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "first_name": {"type": "string", "description": "Patient first name (1-50 alphabetic chars)"},
                        "last_name": {"type": "string", "description": "Patient last name (1-50 alphabetic chars)"},
                        "date_of_birth": {"type": "string", "description": "Date of birth in MM/DD/YYYY format"},
                        "sex": {
                            "type": "string",
                            "enum": ["Male", "Female", "Other", "Decline to Answer"],
                            "description": "Biological sex / demographic selection",
                        },
                        "phone_number": {"type": "string", "description": "Valid 10-digit U.S. phone number"},
                        "email": {"type": "string", "description": "Optional email address"},
                        "address_line_1": {"type": "string", "description": "Street address"},
                        "address_line_2": {"type": "string", "description": "Optional apartment, suite, or unit"},
                        "city": {"type": "string", "description": "City name"},
                        "state": {"type": "string", "description": "2-letter U.S. state abbreviation (e.g., FL, NY)"},
                        "zip_code": {"type": "string", "description": "5-digit or ZIP+4 U.S. postal code"},
                        "insurance_provider": {"type": "string", "description": "Optional insurance company name"},
                        "insurance_member_id": {"type": "string", "description": "Optional alphanumeric member ID"},
                        "preferred_language": {"type": "string", "description": "Preferred language (default English)"},
                        "emergency_contact_name": {"type": "string", "description": "Optional emergency contact full name"},
                        "emergency_contact_phone": {"type": "string", "description": "Optional 10-digit U.S. emergency contact phone"},
                    },
                    "required": [
                        "first_name",
                        "last_name",
                        "date_of_birth",
                        "sex",
                        "phone_number",
                        "address_line_1",
                        "city",
                        "state",
                        "zip_code",
                    ],
                },
            },
        },
        {
            "type": "function",
            "async": False,
            "server": {"url": webhook_url},
            "function": {
                "name": "update_patient",
                "description": (
                    "Update an existing patient record when a returning caller wants to modify their information."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "patient_id": {"type": "string", "description": "UUID of the existing patient"},
                        "first_name": {"type": "string"},
                        "last_name": {"type": "string"},
                        "date_of_birth": {"type": "string", "description": "MM/DD/YYYY"},
                        "sex": {"type": "string", "enum": ["Male", "Female", "Other", "Decline to Answer"]},
                        "phone_number": {"type": "string"},
                        "email": {"type": "string"},
                        "address_line_1": {"type": "string"},
                        "address_line_2": {"type": "string"},
                        "city": {"type": "string"},
                        "state": {"type": "string"},
                        "zip_code": {"type": "string"},
                        "insurance_provider": {"type": "string"},
                        "insurance_member_id": {"type": "string"},
                        "preferred_language": {"type": "string"},
                        "emergency_contact_name": {"type": "string"},
                        "emergency_contact_phone": {"type": "string"},
                    },
                    "required": ["patient_id"],
                },
            },
        },
        {
            "type": "function",
            "async": False,
            "server": {"url": webhook_url},
            "function": {
                "name": "schedule_appointment",
                "description": "Optionally schedule a mock initial appointment after patient registration succeeds.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "patient_id": {"type": "string", "description": "Patient UUID"},
                        "preferred_day": {"type": "string", "description": "Preferred day or date (e.g., Next Tuesday)"},
                        "preferred_time": {"type": "string", "description": "Preferred time (e.g., 10:00 AM)"},
                        "reason": {"type": "string", "description": "Visit reason"},
                    },
                    "required": ["preferred_day", "preferred_time"],
                },
            },
        },
    ]
