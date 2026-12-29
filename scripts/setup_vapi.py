"""
Optional helper script to create or export the Vapi Voice Assistant configuration.

Usage:
  1) Export JSON config for manual copy/paste into Vapi Dashboard:
     python scripts/setup_vapi.py --export --base-url https://your-app.onrender.com

  2) Or automatically create the Assistant in Vapi via API (requires VAPI_API_KEY):
     python scripts/setup_vapi.py --create --base-url https://your-app.onrender.com
"""

import argparse
import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

# Ensure project root is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.voice_agent.prompt import FIRST_MESSAGE, SYSTEM_PROMPT, get_vapi_tools

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)


def build_assistant_payload(base_url: str, webhook_secret: str = "") -> dict:
    webhook_url = f"{base_url.rstrip('/')}/api/vapi/webhook"
    server_config = {"url": webhook_url}
    if webhook_secret:
        server_config["secret"] = webhook_secret

    return {
        "name": "CareCloud Patient Registration Coordinator",
        "firstMessage": FIRST_MESSAGE,
        "transcriber": {
            "provider": "deepgram",
            "model": "nova-2",
            "language": "multi",
        },
        "model": {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "temperature": 0.3,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}],
            "tools": get_vapi_tools(webhook_url),
        },
        "voice": {
            "provider": "11labs",
            "voiceId": "21m00Tcm4TlvDq8ikWAM",  # Rachel (warm, natural female voice)
        },
        "server": server_config,
        "serverMessages": ["tool-calls", "end-of-call-report"],
        "endCallFunctionEnabled": True,
        "silenceTimeoutSeconds": 30,
        "maxDurationSeconds": 600,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export or create Vapi Assistant for CareCloud.")
    parser.add_argument("--base-url", default=os.getenv("PUBLIC_BASE_URL", "https://YOUR_PUBLIC_URL"))
    parser.add_argument("--export", action="store_true", help="Print assistant JSON config")
    parser.add_argument("--create", action="store_true", help="Create assistant via Vapi API")
    args = parser.parse_args()

    payload = build_assistant_payload(args.base_url, os.getenv("VAPI_WEBHOOK_SECRET", ""))

    if args.export or not args.create:
        print(json.dumps(payload, indent=2))
        if not args.create:
            return

    api_key = os.getenv("VAPI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: VAPI_API_KEY is not set in environment or .env", file=sys.stderr)
        sys.exit(1)

    resp = httpx.post(
        "https://api.vapi.ai/assistant",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload,
        timeout=30.0,
    )
    if resp.status_code >= 400:
        print(f"Vapi API error ({resp.status_code}): {resp.text}", file=sys.stderr)
        sys.exit(1)

    data = resp.json()
    print(f"\nCreated Vapi Assistant! ID: {data.get('id')}")
    print("Next step: In Vapi Dashboard -> Phone Numbers, attach this Assistant to a free US number.")


if __name__ == "__main__":
    main()
