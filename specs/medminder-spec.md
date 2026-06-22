# MedMinder — Technical Spec (Architectural North Star)

> Day-5 format: Markdown headers anchor attention; structured config drops to flat YAML.
> Code is disposable; **this spec is the source of truth**. Regenerate the app from it.

## 1. Problem
Roughly half of people on long-term medication don't take it as prescribed, and harmful
**drug–drug interactions** are a leading cause of avoidable ER visits — especially for older
adults juggling 5+ medicines from different prescribers. The information needed to stay safe
exists (drug labels, interaction data) but is fragmented, jargon-heavy, and not organized
around *one person's actual regimen*.

## 2. Goal
A **concierge agent** that turns a plain-language medication list into:
1. A **normalized regimen** (each drug resolved to a standard identity).
2. A **safety report** — pairwise interaction flags with plain-English severity.
3. A **daily schedule** grouped by time-of-day, honoring food/spacing constraints.
4. A clear, **non-prescriptive** summary that always defers to a clinician.

## 3. Non-goals (safety boundary)
- MedMinder **does not** diagnose, prescribe, or tell anyone to start/stop/change a dose.
- MedMinder **does not** store data in the cloud or share it. Session-only by default.
- It is decision *support*, not a medical device.

## 4. Architecture
Multi-agent system (Google ADK). One planner orchestrates three specialists; drug knowledge
comes from a dedicated **MCP server** so the tools are reusable and independently testable.

```
            ┌──────────────────────────────────────────┐
  user ───► │  MedMinder (root / planner — gemini-2.5-pro)│
            │  before_tool_callback  = policy gating      │
            │  before_model_callback = PII redact + scan  │
            └───────┬───────────────┬───────────────┬─────┘
                    │ delegate      │               │
              ┌─────▼─────┐   ┌─────▼──────┐   ┌─────▼──────┐
              │  Intake   │   │ Interaction│   │ Scheduler  │
              │  agent    │   │  Checker   │   │  agent     │
              └─────┬─────┘   └─────┬──────┘   └────────────┘
                    │ MCP tools     │ MCP tools
            ┌───────▼───────────────▼─────────────────────┐
            │  MCP server (FastMCP, stdio)                  │
            │  normalize_drug · check_interactions ·        │
            │  parse_regimen · build_schedule               │
            │  live: RxNav + openFDA  ▸ fallback: seed.json │
            └───────────────────────────────────────────────┘
```

## 5. Agents
- **MedMinder (root, planner):** greets, routes, assembles the final report, appends the
  deterministic disclaimer. Model `gemini-2.5-pro`.
- **Intake:** extracts structured `Medication[]` from free text via `parse_regimen`. `gemini-2.5-flash`.
- **InteractionChecker:** for each drug calls `normalize_drug`, then `check_interactions` over the
  set; returns ranked flags. `gemini-2.5-flash`.
- **Scheduler:** calls `build_schedule` to lay doses across morning/noon/evening/bedtime. `gemini-2.5-flash`.

(Intelligent model routing per Day 1: cheap `flash` for the specialists, `pro` for the planner.)

## 6. Data contracts (flat YAML — nesting kept ≤3 deep)
```yaml
Medication:
  name: string            # as typed by the user, e.g. "warfarin"
  rxcui: string|null      # RxNorm concept id once normalized
  dose: string|null       # "5 mg"
  frequency: string|null  # "once daily", "twice daily"
  with_food: bool|null

InteractionFlag:
  drug_a: string
  drug_b: string
  severity: enum[high, moderate, low, unknown]
  summary: string         # plain-English, sourced
  source: enum[openfda, rxnav, local_seed]

ScheduleSlot:
  time_of_day: enum[morning, noon, evening, bedtime]
  items: [{ name: string, dose: string|null, note: string|null }]
```

## 7. Security requirements (mapped to course Day-4/Day-5)
- **Structural gating** (`policies.yaml`): deny-by-default tool allowlist; block destructive/PII-exfil patterns.
- **PII hygiene:** `redact_pii()` masks email/phone/SSN/DOB before logging or model echo.
- **Indirect-injection defense:** scan tool outputs (openFDA label text is untrusted) for
  instruction-injection patterns; neutralize before they reach the planner.
- **Deterministic safety:** clinician disclaimer + "no advice" guard added in code, not prompt-only.
- **Zero ambient authority:** the MCP server has no write tools and no secrets.

## 8. Deployability
- Local: `adk web` (UI) or `adk run medminder_agent` (CLI), or `python scripts/demo.py` (scripted).
- Container: `Dockerfile` (python:3.12-slim). Cloud: `adk deploy cloud_run` (documented in README).

## 9. Acceptance — see `medminder.feature` (Gherkin). Must pass `tests/` with `MEDMINDER_OFFLINE=1`.
