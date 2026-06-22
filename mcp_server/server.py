"""MedMinder drug-knowledge MCP server (FastMCP, stdio transport).

This is intentionally a *thin* wrapper: all logic lives in `drug_service.py` so it can be
unit-tested without spinning up MCP. ADK's MCPToolset launches this file as a subprocess and
discovers the four @mcp.tool() functions below.

Run standalone (for MCP Inspector / debugging):
    python mcp_server/server.py

The tool descriptions are written for the *agent* — they are the routing interface that tells
each sub-agent when to call which tool.
"""
from __future__ import annotations

import os
import sys

# Allow `python mcp_server/server.py` to import its sibling module when run as a script.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import drug_service  # noqa: E402

mcp = FastMCP("medminder-drug-tools")


@mcp.tool()
def parse_regimen(text: str) -> list[dict]:
    """Extract a structured medication list from free-text the user typed.

    Use this FIRST when the user describes what they take in plain language. Returns one entry
    per medication with best-effort name, dose, frequency and with_food fields.
    """
    return drug_service.parse_regimen(text)


@mcp.tool()
def normalize_drug(name: str) -> dict:
    """Resolve one drug name (brand or generic) to a standard name + RxNorm CUI.

    Use this to canonicalize each medication before checking interactions. Handles brand names
    like 'Tylenol' -> 'acetaminophen'. Returns a `source` field showing data provenance.
    """
    return drug_service.normalize_drug(name)


@mcp.tool()
def check_interactions(drugs: list[str]) -> list[dict]:
    """Check every pair of drugs in the regimen for known drug-drug interactions.

    Pass the full list of drug names at once. Returns flags sorted by severity (high first),
    each with a plain-English summary and a source. An empty list means no known interaction
    was found in the available data (NOT a guarantee of safety).
    """
    return drug_service.check_interactions(drugs)


@mcp.tool()
def build_schedule(meds: list[dict]) -> list[dict]:
    """Lay the regimen out across morning/noon/evening/bedtime slots from each med's frequency.

    Pass the structured medication list (as returned by parse_regimen). Returns one slot per
    populated time-of-day with the medications due then.
    """
    return drug_service.build_schedule(meds)


if __name__ == "__main__":
    mcp.run(transport="stdio")
