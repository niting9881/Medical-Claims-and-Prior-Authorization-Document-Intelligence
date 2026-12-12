"""Synthetic document generator: determinism, scenario quotas, ground truth and rendering."""

import collections
import random

import pytest

from priorauth.document_generator import (
    SCENARIO_WEIGHTS,
    expected_route,
    generate_requests,
    render_text,
    scenario_plan,
    write_documents,
)
from priorauth.npi import is_valid_npi
from priorauth.reference_data import ICD10_CATALOG


def test_deterministic():
    assert generate_requests(10, seed=3) == generate_requests(10, seed=3)
    assert generate_requests(10, seed=3) != generate_requests(10, seed=4)


def test_scenario_quotas():
    plan = collections.Counter(scenario_plan(60, random.Random(1)))
    assert sum(plan.values()) == 60
    for name, w in SCENARIO_WEIGHTS.items():
        if name != "complete":
            assert plan[name] == round(w * 60)


def test_ground_truth_consistency():
    reqs = generate_requests(60, seed=7)
    assert len({r["doc_id"] for r in reqs}) == 60
    for r in reqs:
        assert is_valid_npi(r["provider_npi"]) == (r["scenario"] != "invalid_npi")
        assert (r["diagnosis_code"] in ICD10_CATALOG) == (r["scenario"] != "invalid_icd")
        assert (len(r["clinical_justification"]) < 40) == (r["scenario"] == "missing_justification")
        assert r["urgency"] == ("Expedited" if r["scenario"] == "urgent" else "Standard")
        assert r["expected_route"] == expected_route(r["scenario"], r["cost_tier"])
        assert r["date_of_service"] > r["received_date"]


@pytest.mark.parametrize(
    "scenario,tier,route",
    [
        ("no_auth_required", "standard", "NOT_REQUIRED"),
        ("invalid_npi", "high", "PEND_MISSING_INFO"),
        ("invalid_icd", "standard", "PEND_MISSING_INFO"),
        ("missing_justification", "standard", "PEND_MISSING_INFO"),
        ("urgent", "standard", "CLINICAL_REVIEW"),
        ("complete", "high", "CLINICAL_REVIEW"),
        ("complete", "standard", "FAST_TRACK"),
    ],
)
def test_expected_route(scenario, tier, route):
    assert expected_route(scenario, tier) == route


def test_render_text_contains_key_fields():
    for r in generate_requests(12, seed=5):
        text = render_text(r)
        for key in ("member_id", "provider_npi", "procedure_code", "diagnosis_code"):
            assert r[key] in text
        if r["urgency"] == "Expedited":
            assert "URGENT" in text.upper()


def test_write_documents(tmp_path):
    pytest.importorskip("matplotlib")
    pytest.importorskip("PIL")
    reqs = generate_requests(2, seed=1)
    reqs[0]["file_format"], reqs[1]["file_format"] = "pdf", "png"
    paths = write_documents(reqs, str(tmp_path))
    assert open(paths[0], "rb").read(4) == b"%PDF"
    assert open(paths[1], "rb").read(8) == b"\x89PNG\r\n\x1a\n"
