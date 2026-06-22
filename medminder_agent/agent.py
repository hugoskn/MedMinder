r"""MedMinder ADK multi-agent system.

`root_agent` is the entrypoint discovered by `adk web` / `adk run`.

Architecture: a deterministic SequentialAgent pipeline of four LLM specialists. Each reads the
previous step's output from shared session state (ADK `{key}` instruction templating) and writes
its own via `output_key`:

    intake_agent  --regimen-->  interaction_agent --interactions--\
                  \--regimen-->  scheduler_agent   --schedule----- > reporter_agent --> report

Drug knowledge comes from the MCP server (mcp_server/server.py), mounted per-specialist with a
tool_filter so each agent only sees the tools it needs (least privilege). Every model/tool call
passes through the security guardrails in security.py.

Model routing (Day-1 economics): cheap `gemini-2.5-flash` for the specialists, `gemini-2.5-pro`
for the final synthesis. Both overridable via env vars.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.tools.mcp_tool import MCPToolset, StdioConnectionParams
from mcp import StdioServerParameters

from . import prompts, security

_SERVER = str(Path(__file__).resolve().parent.parent / "mcp_server" / "server.py")
PLANNER_MODEL = os.environ.get("MEDMINDER_PLANNER_MODEL", "gemini-2.5-pro")
WORKER_MODEL = os.environ.get("MEDMINDER_WORKER_MODEL", "gemini-2.5-flash")


def _toolset(tools: list[str]) -> MCPToolset:
    """A stdio MCP connection to the drug-tools server, exposing only `tools` (least privilege)."""
    return MCPToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(command=sys.executable, args=[_SERVER]),
            timeout=30,  # tools may make live HTTP calls; default 5s is too tight.
        ),
        tool_filter=tools,
    )


# Guardrails applied to every specialist that calls tools.
_GUARDED = {"before_tool_callback": security.before_tool_callback, "before_model_callback": security.before_model_callback}

intake_agent = LlmAgent(
    name="intake_agent",
    model=WORKER_MODEL,
    description="Extracts a structured medication list from the user's free text.",
    instruction=prompts.INTAKE_INSTRUCTION,
    tools=[_toolset(["parse_regimen"])],
    output_key="regimen",
    **_GUARDED,
)

interaction_agent = LlmAgent(
    name="interaction_agent",
    model=WORKER_MODEL,
    description="Normalizes drug names and checks the regimen for drug-drug interactions.",
    instruction=prompts.INTERACTION_INSTRUCTION,
    tools=[_toolset(["normalize_drug", "check_interactions"])],
    output_key="interactions",
    **_GUARDED,
)

scheduler_agent = LlmAgent(
    name="scheduler_agent",
    model=WORKER_MODEL,
    description="Builds a morning/noon/evening/bedtime dosing schedule for the regimen.",
    instruction=prompts.SCHEDULER_INSTRUCTION,
    tools=[_toolset(["build_schedule"])],
    output_key="schedule",
    **_GUARDED,
)

reporter_agent = LlmAgent(
    name="reporter_agent",
    model=PLANNER_MODEL,
    description="Synthesizes the final, non-prescriptive summary for the user.",
    instruction=prompts.REPORTER_INSTRUCTION,
    output_key="report",
    before_model_callback=security.before_model_callback,
)

root_agent = SequentialAgent(
    name="medminder",
    description="Safety-first medication concierge: intake -> interactions -> schedule -> report.",
    sub_agents=[intake_agent, interaction_agent, scheduler_agent, reporter_agent],
)
