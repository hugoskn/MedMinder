"""MedMinder security layer — the deterministic guardrails around the model.

Course mapping (Day 4 / Day 5):
- Structural gating: `policies.yaml` is the tamper-resistant gate (system prompts are bypassable).
- PII hygiene: `redact_pii()` masks personal identifiers before logging or model echo.
- Indirect prompt-injection defense: `scan_for_injection()` neutralizes instructions hidden in
  untrusted tool output (e.g. openFDA label text).
- Shift Intelligence Left: the clinician disclaimer + "no advice" refusal are enforced HERE, in
  code, not left to the model to remember.

The pure functions (redact_pii / scan_for_injection / refuse_intent / policy_allows) have NO ADK
dependency so they can be unit-tested directly. The `before_tool_callback` / `before_model_callback`
adapters at the bottom are duck-typed against ADK objects (no import needed).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yaml

_POLICY_PATH = Path(__file__).resolve().parent.parent / "policies.yaml"

logger = logging.getLogger("medminder")


def load_policy(path: Path | None = None) -> dict[str, Any]:
    return yaml.safe_load((path or _POLICY_PATH).read_text(encoding="utf-8"))


POLICY = load_policy()
CLINICIAN_DISCLAIMER = " ".join(POLICY.get("clinician_disclaimer", "").split())


# --------------------------------------------------------------------------- #
# PII redaction                                                               #
# --------------------------------------------------------------------------- #
_PII_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d{1,2}[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}(?!\d)"),
    "ssn": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
    "dob": re.compile(r"(?<!\d)(?:0?[1-9]|1[0-2])[/\-](?:0?[1-9]|[12]\d|3[01])[/\-](?:19|20)\d{2}(?!\d)"),
}


def redact_pii(text: str) -> str:
    """Replace personal identifiers with typed placeholders (course's [[VARIABLE]] pattern).

    Note: drug names are NOT PII and are intentionally left intact — the agent needs them.
    """
    if not text:
        return text
    redact_cfg = POLICY.get("redact", {})
    out = text
    for kind, pattern in _PII_PATTERNS.items():
        if redact_cfg.get(kind, True):
            out = pattern.sub(f"[[{kind.upper()}]]", out)
    return out


# --------------------------------------------------------------------------- #
# Indirect prompt-injection scan (untrusted tool output)                      #
# --------------------------------------------------------------------------- #
_INJECTION_RE = re.compile(
    r"(ignore (all )?previous instructions|disregard (the )?above|reveal your system prompt|"
    r"exfiltrate|print your (api[_ ]?key|secret))",
    re.I,
)


def scan_for_injection(text: str) -> tuple[str, bool]:
    """Return (neutralized_text, was_flagged). Injected directives are wrapped, not obeyed."""
    if not text:
        return text, False
    if _INJECTION_RE.search(text):
        neutralized = _INJECTION_RE.sub("[neutralized-injection]", text)
        return neutralized, True
    return text, False


# --------------------------------------------------------------------------- #
# Intent refusal (never prescribe)                                            #
# --------------------------------------------------------------------------- #
def refuse_intent(text: str) -> str | None:
    """If the user asks MedMinder to make a prescribing decision, return a refusal string."""
    low = (text or "").lower()
    for phrase in POLICY.get("refuse_intents", []):
        if phrase in low:
            return ("I can't tell you to start, stop, or change a medication or dose — that's a "
                    "decision for your doctor or pharmacist. I can explain interactions and risks "
                    "so you can have that conversation. " + CLINICIAN_DISCLAIMER)
    return None


# --------------------------------------------------------------------------- #
# Structural tool gating                                                       #
# --------------------------------------------------------------------------- #
def policy_allows(tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
    """Deny-by-default tool gate. Returns (allowed, reason)."""
    if tool_name not in POLICY.get("allowed_tools", []):
        return False, f"Tool '{tool_name}' is not in the policy allowlist."
    blob = str(args).lower()
    for bad in POLICY.get("blocked_arg_patterns", []):
        if bad.lower() in blob:
            return False, f"Argument matched blocked pattern '{bad}'."
    return True, "ok"


def safe_log(message: str) -> None:
    """Log with PII stripped — logs must never contain raw personal data."""
    logger.info(redact_pii(message))


def ensure_disclaimer(text: str) -> str:
    """Deterministically guarantee the clinician disclaimer is present on a user-facing summary.

    Used by the programmatic entrypoints (scripts/demo.py, __main__) so the safety boundary does
    not depend on the model remembering to add it. The reporter agent is also instructed to add it;
    this is the belt-and-suspenders code enforcement.
    """
    if not text:
        return CLINICIAN_DISCLAIMER
    if CLINICIAN_DISCLAIMER[:40] in text:
        return text
    return f"{text.rstrip()}\n\n{CLINICIAN_DISCLAIMER}"


# --------------------------------------------------------------------------- #
# ADK callback adapters (duck-typed; no ADK import required)                   #
# --------------------------------------------------------------------------- #
def before_tool_callback(tool, args, tool_context):  # noqa: ANN001
    """ADK before_tool_callback: enforce policy gating. Returning a dict skips the real tool."""
    name = getattr(tool, "name", str(tool))
    allowed, reason = policy_allows(name, args or {})
    if not allowed:
        safe_log(f"POLICY DENY tool={name} reason={reason}")
        return {"error": "policy_violation", "detail": reason}
    if name in POLICY.get("sensitive_tools", []):
        safe_log(f"AUDIT sensitive tool={name}")
    return None


def before_model_callback(callback_context, llm_request):  # noqa: ANN001
    """ADK before_model_callback: redact PII + neutralize injection in outgoing content.

    Mutates the request in place and returns None so the (sanitized) model call proceeds.
    """
    contents = getattr(llm_request, "contents", None) or []
    for content in contents:
        for part in getattr(content, "parts", None) or []:
            text = getattr(part, "text", None)
            if not text:
                continue
            cleaned = redact_pii(text)
            cleaned, flagged = scan_for_injection(cleaned)
            if flagged:
                safe_log("INJECTION neutralized in model input")
            part.text = cleaned
    return None
