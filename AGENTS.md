# AGENTS.md — MedMinder

> Project DNA. Always-loaded static context for any coding agent working in this repo.
> Keep this tight. Add a rule each time an agent misbehaves.

## What this is
MedMinder is a **safety-first medication concierge** built as a **Google ADK multi-agent system**.
A user lists the medicines they take; MedMinder normalizes each drug, checks for
drug–drug interactions, builds a daily dosing schedule, and surfaces safety flags —
**without ever giving definitive medical advice**. It is a *Concierge Agents* track entry
for the Kaggle "AI Agents: Intensive Vibe Coding" capstone.

## Stack (pinned — do not "upgrade" from training-data memory)
- Python 3.12
- `google-adk==2.3.0` (agents, orchestration, `MCPToolset`, callbacks)
- `mcp==1.28.0` (FastMCP server, stdio transport)
- `google-genai==2.9.0` (Gemini models: `gemini-2.5-flash` default, `gemini-2.5-pro` for the planner)
- `requests==2.34.2`, `PyYAML==6.0.3`
- Model auth via `GEMINI_API_KEY` env var only.

## Hard rules (non-negotiable)
1. **No secrets in code.** Read `GEMINI_API_KEY` from the environment. Never hardcode keys.
   `.env` is gitignored; only `.env.example` is committed.
2. **No medical advice.** The agent flags and explains; it never tells a user to start, stop,
   or change a dose. A clinician disclaimer is appended **deterministically in code**, not left
   to the model (Shift Intelligence Left — see `medminder_agent/security.py`).
3. **Deny-by-default tools.** Tool calls pass through `policies.yaml` structural gating in
   `before_tool_callback`. If a tool/arg is not allowed, the call is short-circuited.
4. **PII never hits logs raw.** All logging goes through `redact_pii()`.
5. **Demos must not break on network.** Drug lookups try live public APIs (RxNav, openFDA) with a
   short timeout, then fall back to the local seed dataset. `MEDMINDER_OFFLINE=1` forces seed-only.

## Layout / router
- `medminder_agent/` — ADK app (`adk web` / `adk run` target). `root_agent` lives in `agent.py`.
- `medminder_agent/security.py` — guardrail callbacks (policy gating, PII, injection scan, disclaimer).
- `mcp_server/` — FastMCP server + pure `drug_service.py` (testable, no MCP/ADK deps).
- `skills/medication-safety-check/SKILL.md` — the runbook the agents follow. **Read this when reasoning about the medication-safety flow.**
- `specs/` — the source of truth: technical spec + Gherkin BDD scenarios. **Code is regenerable from the spec.**
- `tests/` — hermetic unit tests (no network, no Gemini key needed). Run with `MEDMINDER_OFFLINE=1`.

## Workflow
- Spec-driven: change `specs/` first, then code, then tests.
- Run tests before claiming done: `MEDMINDER_OFFLINE=1 python -m pytest -q`.
- Keep the writeup at `writeup.md` under 2,500 words.
