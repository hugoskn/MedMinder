"""Pure drug-knowledge service powering MedMinder's MCP tools.

Design notes (read before changing):
- This module has **no MCP and no ADK dependency** so it stays trivially unit-testable.
  `mcp_server/server.py` is a thin FastMCP wrapper around these functions.
- Every lookup is **resilient**: it tries a free public API (RxNav / openFDA) with a short
  timeout, then falls back to the local `seed_data.json`. Set MEDMINDER_OFFLINE=1 to skip the
  network entirely (used by the hermetic test suite and for flake-free demos).
- Inputs are normalized through a brand->generic alias map so "Coumadin + Advil" still matches
  "warfarin + ibuprofen".
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import requests

_SEED_PATH = Path(__file__).with_name("seed_data.json")
_HTTP_TIMEOUT = 3  # seconds — keep tools snappy so we stay within the MCP request timeout.
_RXNAV = "https://rxnav.nlm.nih.gov/REST/rxcui.json"
_OPENFDA_LABEL = "https://api.fda.gov/drug/label.json"


def _use_openfda() -> bool:
    """openFDA interaction enrichment is opt-in: it's low-precision and adds slow sequential HTTP.

    The curated seed dataset is the fast, authoritative source for known dangerous pairs; set
    MEDMINDER_USE_OPENFDA=1 to also scan openFDA label text for additional (UNKNOWN-severity) hits.
    """
    return not _offline() and os.environ.get("MEDMINDER_USE_OPENFDA", "").strip() in {"1", "true", "TRUE", "yes"}


@lru_cache(maxsize=1)
def _seed() -> dict[str, Any]:
    return json.loads(_SEED_PATH.read_text(encoding="utf-8"))


def _offline() -> bool:
    return os.environ.get("MEDMINDER_OFFLINE", "").strip() in {"1", "true", "TRUE", "yes"}


@lru_cache(maxsize=1)
def _known_drugs() -> list[str]:
    """All drug names the seed knows about, longest first (for greedy phrase reduction)."""
    seed = _seed()
    known = set(seed["rxcui"].keys())
    known.update(seed["aliases"].values())
    for row in seed["interactions"]:
        known.update({row["a"], row["b"]})
    return sorted(known, key=len, reverse=True)


def canonical(name: str) -> str:
    """Resolve a drug name to a canonical generic.

    1) exact brand->generic alias ("coumadin" -> "warfarin");
    2) exact known generic stays as-is;
    3) otherwise reduce a multi-word/brand phrasing to a known ingredient it contains
       ("potassium supplement" -> "potassium", "baby aspirin" -> "aspirin").
    """
    key = re.sub(r"\s+", " ", (name or "").strip().lower())
    if key in _seed()["aliases"]:
        return _seed()["aliases"][key]
    if key in _seed()["rxcui"]:
        return key
    for known in _known_drugs():
        if re.search(rf"\b{re.escape(known)}\b", key):
            return known
    return key


def _http_get_json(url: str, params: dict[str, str]) -> dict[str, Any] | None:
    if _offline():
        return None
    try:
        resp = requests.get(url, params=params, timeout=_HTTP_TIMEOUT, headers={"User-Agent": "MedMinder/1.0"})
        if resp.status_code == 200:
            return resp.json()
    except (requests.RequestException, ValueError):
        return None
    return None


# --------------------------------------------------------------------------- #
# Tool 1: parse free-text regimen into structured medications                 #
# --------------------------------------------------------------------------- #
_DOSE_RE = re.compile(r"(\d+(?:\.\d+)?\s?(?:mg|mcg|g|ml|units?|iu))", re.I)
# Ordered most-specific -> least-specific so "twice daily" wins over the bare "daily" variant.
_FREQ_PRIORITY = [
    ("three times daily", ["three times daily", "tid", "3x", "thrice"]),
    ("twice daily", ["twice daily", "twice a day", "bid", "2x", "two times"]),
    ("at bedtime", ["bedtime", "at night", "nightly", "qhs", "before bed"]),
    ("in the morning", ["in the morning", "with breakfast"]),
    ("once daily", ["once daily", "once a day", "qd", "every day", "daily", "1x"]),
]
# Matches a clock time like "8 am" / "8am" but NOT the verb "am" ("I am taking...").
_AM_TIME_RE = re.compile(r"\b\d{1,2}\s*am\b")


def _detect_frequency(text: str) -> str | None:
    low = f" {text.lower()} "
    for canon, variants in _FREQ_PRIORITY:
        if any(v in low for v in variants):
            return canon
    if _AM_TIME_RE.search(low):
        return "in the morning"
    return None


def parse_regimen(text: str) -> list[dict[str, Any]]:
    """Best-effort deterministic parse of a free-text medication list.

    Splits on newlines, commas, semicolons and ' and '. Each clause yields one Medication
    with whatever (name, dose, frequency, with_food) could be detected. The LLM Intake agent
    uses this as a structured baseline and may refine it.
    """
    meds: list[dict[str, Any]] = []
    clauses = re.split(r"[\n;,]|\band\b", text or "", flags=re.I)
    for clause in clauses:
        clause = clause.strip(" .")
        if not clause:
            continue
        dose_match = _DOSE_RE.search(clause)
        dose = dose_match.group(1).strip() if dose_match else None
        freq = _detect_frequency(clause)
        with_food = True if re.search(r"with food|with meals|with breakfast|with dinner", clause, re.I) else None
        # Drug name = the leading word(s) before the dose/frequency noise.
        name = clause
        if dose_match:
            name = clause[: dose_match.start()]
        name = re.sub(r"\b(take|takes|taking|i|my|a|the)\b", "", name, flags=re.I)
        name = re.sub(r"[^a-zA-Z\-\s]", " ", name)
        name = re.sub(r"\s+", " ", name).strip()
        if not name:
            continue
        meds.append({"name": name.lower(), "rxcui": None, "dose": dose, "frequency": freq, "with_food": with_food})
    return meds


# --------------------------------------------------------------------------- #
# Tool 2: normalize a drug name to an RxNorm identity                         #
# --------------------------------------------------------------------------- #
def normalize_drug(name: str) -> dict[str, Any]:
    """Resolve a drug name to a normalized name + RxNorm CUI.

    Live path: RxNav `rxcui` endpoint. Fallback: alias map + local rxcui table.
    Always returns a dict with a `source` so callers can see provenance.
    """
    canon = canonical(name)
    data = _http_get_json(_RXNAV, {"name": canon})
    if data:
        ids = (data.get("idGroup") or {}).get("rxnormId") or []
        if ids:
            return {"name": canon, "normalized_name": canon, "rxcui": ids[0], "source": "rxnav"}
    seed_rxcui = _seed()["rxcui"].get(canon)
    return {"name": canon, "normalized_name": canon, "rxcui": seed_rxcui, "source": "local_seed"}


# --------------------------------------------------------------------------- #
# Tool 3: check pairwise interactions across a regimen                        #
# --------------------------------------------------------------------------- #
def _seed_interaction(a: str, b: str) -> dict[str, Any] | None:
    for row in _seed()["interactions"]:
        pair = {row["a"], row["b"]}
        if pair == {a, b}:
            return {"drug_a": a, "drug_b": b, "severity": row["severity"], "summary": row["summary"], "source": "local_seed"}
    return None


def _openfda_mentions(a: str, b: str) -> dict[str, Any] | None:
    """If drug A's openFDA label text mentions drug B in its interactions section, flag it."""
    data = _http_get_json(_OPENFDA_LABEL, {"search": f"openfda.generic_name:{a}", "limit": "1"})
    if not data or not data.get("results"):
        return None
    label = data["results"][0]
    text = " ".join(label.get("drug_interactions", []) or []).lower()
    if re.search(rf"\b{re.escape(b)}\b", text):
        snippet = text[:240].strip()
        return {"drug_a": a, "drug_b": b, "severity": "unknown", "summary": f"openFDA label for {a} mentions {b}: {snippet}", "source": "openfda"}
    return None


def check_interactions(drugs: list[str]) -> list[dict[str, Any]]:
    """Return interaction flags for every unique pair in `drugs`.

    Seed dataset is authoritative for known dangerous pairs; optional openFDA enrichment
    (MEDMINDER_USE_OPENFDA=1) adds best-effort coverage. Deduplicates and sorts by severity.
    """
    canon = sorted({canonical(d) for d in drugs if d and d.strip()})
    flags: list[dict[str, Any]] = []
    for i in range(len(canon)):
        for j in range(i + 1, len(canon)):
            a, b = canon[i], canon[j]
            flag = _seed_interaction(a, b)
            if not flag and _use_openfda():
                flag = _openfda_mentions(a, b) or _openfda_mentions(b, a)
            if flag:
                flags.append(flag)
    order = {"high": 0, "moderate": 1, "low": 2, "unknown": 3}
    flags.sort(key=lambda f: order.get(f["severity"], 9))
    return flags


# --------------------------------------------------------------------------- #
# Tool 4: build a time-of-day dosing schedule                                 #
# --------------------------------------------------------------------------- #
_SLOTS = ["morning", "noon", "evening", "bedtime"]


def _slots_for(frequency: str | None) -> list[str]:
    f = (frequency or "once daily").lower()
    if "bedtime" in f:
        return ["bedtime"]
    if "morning" in f:
        return ["morning"]
    if "three" in f or "tid" in f:
        return ["morning", "noon", "evening"]
    if "twice" in f or "bid" in f:
        return ["morning", "evening"]
    return ["morning"]


def build_schedule(meds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lay each medication across morning/noon/evening/bedtime slots based on its frequency."""
    buckets: dict[str, list[dict[str, Any]]] = {s: [] for s in _SLOTS}
    for med in meds:
        name = med.get("name", "")
        if not name:
            continue
        note = "with food" if med.get("with_food") else None
        for slot in _slots_for(med.get("frequency")):
            buckets[slot].append({"name": name, "dose": med.get("dose"), "note": note})
    return [{"time_of_day": s, "items": buckets[s]} for s in _SLOTS if buckets[s]]
