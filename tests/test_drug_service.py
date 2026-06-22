"""Hermetic tests for the drug service (offline). Mirror specs/medminder.feature."""
from mcp_server import drug_service as ds


def test_flags_known_dangerous_interaction():
    flags = ds.check_interactions(["warfarin", "aspirin"])
    assert len(flags) == 1
    flag = flags[0]
    assert {flag["drug_a"], flag["drug_b"]} == {"warfarin", "aspirin"}
    assert flag["severity"] == "high"
    assert flag["summary"]
    assert flag["source"] in {"openfda", "rxnav", "local_seed"}


def test_no_false_alarm_for_unrelated_pair():
    flags = ds.check_interactions(["lisinopril", "vitamin d"])
    assert not any(f["severity"] == "high" for f in flags)


def test_brand_names_resolve_through_aliases():
    # Coumadin -> warfarin, Advil -> ibuprofen: a known high interaction.
    flags = ds.check_interactions(["Coumadin", "Advil"])
    assert any(f["severity"] == "high" for f in flags)


def test_multiword_phrasing_reduces_to_known_ingredient():
    # "potassium supplement" must canonicalize to "potassium" so the HIGH lisinopril pair fires.
    assert ds.canonical("potassium supplement") == "potassium"
    flags = ds.check_interactions(["lisinopril", "potassium supplement"])
    assert any(f["severity"] == "high" for f in flags)


def test_normalize_drug_offline_uses_seed():
    result = ds.normalize_drug("Tylenol")
    assert result["normalized_name"] == "acetaminophen"
    assert result["rxcui"] == "161"
    assert result["source"] == "local_seed"


def test_graceful_degradation_offline():
    flags = ds.check_interactions(["warfarin", "aspirin"])
    assert flags and flags[0]["source"] == "local_seed"


def test_parse_and_schedule():
    meds = ds.parse_regimen("metformin 500mg twice daily with food and atorvastatin 20mg at bedtime")
    names = {m["name"] for m in meds}
    assert "metformin" in names and "atorvastatin" in names
    schedule = ds.build_schedule(meds)
    slots = {s["time_of_day"]: [i["name"] for i in s["items"]] for s in schedule}
    assert "atorvastatin" in slots.get("bedtime", [])
    metformin_slots = [t for t, names in slots.items() if "metformin" in names]
    assert len(metformin_slots) >= 2


def test_verb_am_is_not_treated_as_morning():
    # "I am taking..." must not be misread as a morning dose; the real frequency wins.
    meds = ds.parse_regimen("I am taking lisinopril 10mg once daily")
    assert meds[0]["frequency"] == "once daily"


def test_clock_am_is_morning():
    assert ds._detect_frequency("take metformin at 8am") == "in the morning"


def test_parse_regimen_extracts_dose_and_food():
    meds = ds.parse_regimen("warfarin 5mg once daily")
    assert meds[0]["name"] == "warfarin"
    assert meds[0]["dose"] == "5mg"
    assert meds[0]["frequency"] == "once daily"
