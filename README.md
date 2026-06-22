# 💊 MedMinder — a safety-first medication concierge

> **Track:** Concierge Agents · **Built with:** Google ADK + Gemini + MCP
> Kaggle "AI Agents: Intensive Vibe Coding" Capstone.

MedMinder turns a plain-language list of the medicines you take into a **clear safety report**:
it normalizes each drug, checks every pair for **drug–drug interactions**, builds a **daily
schedule**, and explains it all in plain English — **without ever giving medical advice**.

It is a multi-agent system where four specialists collaborate, drawing drug knowledge from a
dedicated **MCP server**, behind a deterministic **security layer** designed for sensitive health data.

```
You: "I take warfarin 5mg daily, aspirin 81mg, lisinopril 10mg in the morning, and a potassium supplement."

MedMinder:
  ⚠️ HIGH — warfarin + aspirin: together they sharply raise the risk of serious bleeding.
  ⚠️ HIGH — lisinopril + potassium: can push blood potassium dangerously high.
  🕗 Morning: warfarin, aspirin, lisinopril, potassium
  This is decision support, not medical advice. Please review these with your doctor or pharmacist…
```

---

## Why agents (and why this design)

A single prompt could *talk about* drug interactions, but a **real safety task** needs structure:
canonical drug identities, a reliable interaction lookup, deterministic scheduling, and hard safety
rules that don't depend on the model "remembering" them. So MedMinder is built as a small **factory**:

- **Specialized agents** reduce each step's search space (intake ≠ interaction-checking ≠ scheduling).
- **Tools live in an MCP server**, so the drug knowledge is reusable, independently testable, and
  swappable — not melted into a prompt.
- **The safety boundary is code, not vibes.** Policy gating, PII redaction, injection scanning, and
  the clinician disclaimer are enforced deterministically (Shift Intelligence Left).

## Architecture

```mermaid
flowchart TD
    U([User: free-text regimen]) --> ROOT
    subgraph ROOT[SequentialAgent: medminder]
      direction LR
      A[intake_agent\ngemini-2.5-flash] --> B[interaction_agent\ngemini-2.5-flash]
      B --> C[scheduler_agent\ngemini-2.5-flash]
      C --> D[reporter_agent\ngemini-2.5-pro]
    end
    A -. parse_regimen .-> M
    B -. normalize_drug / check_interactions .-> M
    C -. build_schedule .-> M
    subgraph SEC[Security guardrails on every model/tool call]
      G1[before_tool_callback\npolicy gating]
      G2[before_model_callback\nPII redact + injection scan]
    end
    subgraph M[MCP server · FastMCP/stdio]
      direction TB
      T1[parse_regimen]; T2[normalize_drug]; T3[check_interactions]; T4[build_schedule]
      DS[(RxNav + openFDA\nlive APIs)] --- SEED[(seed_data.json\noffline fallback)]
    end
    ROOT --> R([Plain-English safety report + disclaimer])
```

Data flows through shared session state: `intake → regimen`, `interaction → interactions`,
`scheduler → schedule`, `reporter → report`. See [`specs/medminder-spec.md`](specs/medminder-spec.md)
and [`docs/architecture.md`](docs/architecture.md).

## Course concepts demonstrated

| Concept (rubric) | Where | How |
|---|---|---|
| **Agent / Multi-agent system (ADK)** | `medminder_agent/agent.py` | `SequentialAgent` orchestrating 4 `LlmAgent` specialists with model routing |
| **MCP Server** | `mcp_server/` | FastMCP stdio server, 4 tools, mounted via ADK `MCPToolset` with per-agent `tool_filter` (least privilege) |
| **Security features** | `medminder_agent/security.py`, `policies.yaml` | deny-by-default tool gating, PII redaction, indirect-injection scan, deterministic disclaimer, no hardcoded secrets |
| **Deployability** | `Dockerfile`, this README | local CLI / `adk web` / Docker / `adk deploy cloud_run` |
| **Agent Skills** | `skills/medication-safety-check/SKILL.md` | portable runbook with progressive disclosure |
| **Antigravity** *(in video)* | — | the project was vibe-coded in an agentic IDE with terminal sandboxing |

(The rubric asks for **≥3**; MedMinder demonstrates **6**.)

## Quickstart

```bash
# 1. Install (Python 3.12)
python -m venv .venv && source .venv/Scripts/activate   # Windows Git Bash
#                       source .venv/bin/activate        # macOS/Linux
pip install -r requirements.txt

# 2. Add your free Gemini key (https://aistudio.google.com/apikey)
cp .env.example .env        # then edit .env and paste your key

# 3a. Run the scripted demo (easiest)
python scripts/demo.py
python scripts/demo.py "I take Coumadin 5mg daily, Advil for my knee, and lisinopril 10mg"

# 3b. Or launch the ADK web UI and chat with MedMinder
adk web .                   # open http://localhost:8000, pick "medminder"

# 3c. Or the interactive CLI
adk run medminder_agent
```

### Run with Docker

```bash
docker build -t medminder .
docker run --rm -p 8080:8080 -e GEMINI_API_KEY=your-key medminder   # http://localhost:8080
```

### Deploy to Cloud Run (optional)

ADK ships a one-command deploy. The agent is stateless, so it scales cleanly:

```bash
adk deploy cloud_run --project YOUR_PROJECT --region us-central1 medminder_agent
```

## Testing

The unit tests are **hermetic** — no network, no API key. They force the offline fallback and
mirror the Gherkin scenarios in [`specs/medminder.feature`](specs/medminder.feature):

```bash
pip install -r requirements-dev.txt
python -m pytest -q          # 18 tests: drug service + security layer
```

What's verified without a key: drug lookups & interaction logic, graceful offline degradation,
policy gating, PII redaction, injection neutralization, prescribing-intent refusal, and the
ADK→MCP stdio handshake. The Gemini key is only needed to run the live LLM pipeline.

## Project structure

```
medminder/
├── medminder_agent/        # ADK app (adk web / adk run target)
│   ├── agent.py            #   SequentialAgent pipeline + MCP toolsets + guardrails
│   ├── prompts.py          #   specialist instructions (state-templated)
│   └── security.py         #   policy gating · PII · injection · disclaimer
├── mcp_server/             # FastMCP server
│   ├── server.py           #   4 tools over stdio
│   ├── drug_service.py     #   pure, testable logic (RxNav/openFDA + fallback)
│   └── seed_data.json      #   offline knowledge base
├── skills/medication-safety-check/SKILL.md
├── specs/                  # spec + Gherkin BDD (source of truth)
├── tests/                  # hermetic unit tests
├── scripts/demo.py         # scripted end-to-end demo
├── policies.yaml           # the structural security gate
└── Dockerfile
```

## Security & safety model

- **No secrets in code.** `GEMINI_API_KEY` is read from the environment; `.env` is gitignored.
- **Deny-by-default tools.** `policies.yaml` allowlists exactly four tools; anything else is blocked
  in `before_tool_callback`.
- **Untrusted tool output is scanned** for prompt-injection before it reaches the planner.
- **PII never hits logs raw** — `redact_pii()` masks email/phone/SSN/DOB.
- **MedMinder never prescribes.** Prescribing-intent requests are refused; every summary ends with a
  clinician disclaimer, enforced in code.

## Data sources & disclaimer

Drug **normalization** uses the live NLM **RxNav/RxNorm** API. **Interaction checks** use a curated,
plain-English dataset that is fast and authoritative for known dangerous pairs; optional **openFDA**
label enrichment can be enabled with `MEDMINDER_USE_OPENFDA=1`. A local seed dataset also provides
full offline operation (`MEDMINDER_OFFLINE=1`). Every result carries its `source`.
**MedMinder is decision support, not medical advice, and is not a medical device.** It does not
diagnose or prescribe. Always confirm medication decisions with a qualified clinician.

## License

Per the competition rules (Winner License), this submission is licensed under
**[CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/)**. The source code is
additionally available under the OSI-approved **[MIT License](LICENSE)**. See
[`LICENSE`](LICENSE) for both grants.
