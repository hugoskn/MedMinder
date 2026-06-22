"""Scripted, end-to-end MedMinder demo (no web UI needed).

Runs the full ADK pipeline on a sample regimen and prints the final report. This is the easiest
way to verify the system and the clip to record for the submission video.

Usage:
    python scripts/demo.py
    python scripts/demo.py "I take Coumadin 5mg daily, Advil for my knee, and lisinopril 10mg"

Requires GEMINI_API_KEY (in your environment or in a .env file at the repo root).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))


def _load_dotenv() -> None:
    """Tiny .env loader so we don't add a python-dotenv dependency."""
    env_path = _ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")  # tolerate accidental surrounding quotes
        # .env is authoritative for this project, so it overrides a stale shell var of the same name
        # (avoids the confusing case where an old exported GEMINI_API_KEY silently shadows .env).
        os.environ[key.strip()] = value


_load_dotenv()

from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from medminder_agent.agent import root_agent  # noqa: E402
from medminder_agent.security import ensure_disclaimer  # noqa: E402

SAMPLE = "I take warfarin 5mg once daily, aspirin 81mg daily, lisinopril 10mg in the morning, and a potassium supplement."


async def run(regimen: str) -> str:
    runner = InMemoryRunner(agent=root_agent, app_name="medminder")
    session = await runner.session_service.create_session(app_name="medminder", user_id="demo-user")
    message = types.Content(role="user", parts=[types.Part(text=regimen)])
    async for event in runner.run_async(user_id="demo-user", session_id=session.id, new_message=message):
        if event.content and event.content.parts:
            author = getattr(event, "author", "?")
            for part in event.content.parts:
                if getattr(part, "text", None):
                    print(f"\n--- [{author}] ---\n{part.text.strip()}")
    session = await runner.session_service.get_session(app_name="medminder", user_id="demo-user", session_id=session.id)
    return session.state.get("report", "")


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY is not set. Copy .env.example to .env and add your free key from https://aistudio.google.com/apikey")
    regimen = sys.argv[1] if len(sys.argv) > 1 else SAMPLE
    print(f"Regimen: {regimen}")
    report = asyncio.run(run(regimen))
    print("\n================ MedMinder summary ================\n")
    print(ensure_disclaimer(report))


if __name__ == "__main__":
    main()
