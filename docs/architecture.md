# MedMinder — Architecture

## Component view

```mermaid
flowchart LR
    subgraph Client
      U([User])
      WEB[adk web UI / CLI / demo.py]
    end
    U --> WEB --> ROOT

    subgraph Agents[medminder_agent — Google ADK]
      ROOT[SequentialAgent\nmedminder]
      I[intake_agent]
      X[interaction_agent]
      S[scheduler_agent]
      R[reporter_agent]
      ROOT --> I --> X --> S --> R
    end

    subgraph Guardrails[security.py + policies.yaml]
      PG[Policy gate\nbefore_tool_callback]
      PII[PII + injection\nbefore_model_callback]
    end
    I -.-> PG
    X -.-> PG
    S -.-> PG
    I -.-> PII
    R -.-> PII

    subgraph MCP[mcp_server — FastMCP / stdio]
      TL[parse_regimen · normalize_drug\ncheck_interactions · build_schedule]
      LIVE[(RxNav + openFDA)]
      FB[(seed_data.json)]
      TL --> LIVE
      TL --> FB
    end
    I -->|MCPToolset| MCP
    X -->|MCPToolset| MCP
    S -->|MCPToolset| MCP
```

## Request sequence (one regimen)

```mermaid
sequenceDiagram
    participant U as User
    participant Root as SequentialAgent
    participant Intk as intake_agent
    participant Intr as interaction_agent
    participant Sch as scheduler_agent
    participant Rep as reporter_agent
    participant MCP as MCP server

    U->>Root: "I take warfarin, aspirin, lisinopril, potassium"
    Root->>Intk: run (state: user message)
    Intk->>MCP: parse_regimen(text)
    MCP-->>Intk: [{name, dose, freq, with_food}, ...]
    Note over Intk: writes state["regimen"]
    Root->>Intr: run (reads {regimen})
    Intr->>MCP: normalize_drug(each)
    Intr->>MCP: check_interactions([...])
    MCP-->>Intr: flags sorted high→low (+source)
    Note over Intr: writes state["interactions"]
    Root->>Sch: run (reads {regimen})
    Sch->>MCP: build_schedule(meds)
    MCP-->>Sch: morning/noon/evening/bedtime slots
    Note over Sch: writes state["schedule"]
    Root->>Rep: run (reads {regimen,interactions,schedule})
    Rep-->>U: plain-English summary + clinician disclaimer
```

## Why a SequentialAgent (not LLM transfer)

A medication safety check is a **fixed pipeline** (intake → interactions → schedule → report).
A deterministic `SequentialAgent` makes the trajectory predictable and demoable, removes the
failure mode of the planner forgetting a step, and keeps each specialist's context small (each
reads only the prior state it needs). The specialists are still full LLM agents — they reason over
tool results and write natural-language findings — but the *orchestration* is deterministic.

## Resilience: live data with offline fallback

Normalization tries the live RxNav API (3-second timeout) and falls back to the seed table.
Interaction checks are seed-primary (fast, curated, authoritative for known pairs); optional
openFDA label enrichment is opt-in via `MEDMINDER_USE_OPENFDA=1`. Each result carries a `source`
field (`rxnav` / `openfda` / `local_seed`) so provenance is always visible. Setting
`MEDMINDER_OFFLINE=1` forces seed-only — used by the hermetic test suite and for flake-free demos.

## Security layers (defense in depth)

| Layer | Mechanism | Threat addressed |
|---|---|---|
| Structural gate | `policies.yaml` allowlist in `before_tool_callback` | rogue/unexpected tool calls |
| Argument filter | blocked substrings (api_key, "ignore previous…") | data exfiltration / injection via args |
| Input sanitization | `before_model_callback` PII redaction | personal data leaking to model/logs |
| Output guard | `scan_for_injection` on tool results | indirect prompt injection from openFDA text |
| Intent refusal | `refuse_intent` + `policies.yaml: refuse_intents` | the agent prescribing/advising |
| Deterministic disclaimer | `ensure_disclaimer` | safety boundary not depending on the model |
| Zero ambient authority | MCP server has no write tools, no secrets | blast-radius containment |

## Model routing (cost)

`gemini-2.5-flash` for the three high-frequency specialists; `gemini-2.5-pro` only for the final
synthesis. Both overridable via `MEDMINDER_WORKER_MODEL` / `MEDMINDER_PLANNER_MODEL`.
