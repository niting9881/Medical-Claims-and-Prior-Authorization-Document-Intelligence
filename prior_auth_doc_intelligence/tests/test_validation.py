"""Validation rules and routing decisions."""

import datetime as dt

import pytest

from priorauth.reference_data import reference_dataframes
from priorauth.validation import route_requests, validate_requests

COLS = (
    "doc_id string, member_id string, provider_npi string, procedure_code string, diagnosis_code string, "
    "date_of_service date, clinical_justification string, urgency string, service_category string, "
    "member_id_confidence double, provider_npi_confidence double, procedure_code_confidence double, "
    "diagnosis_code_confidence double, received_at timestamp"
)
JUST = "Patient failed 8 weeks of conservative therapy; imaging needed to guide treatment."
DOS = dt.date(2026, 2, 1)
RECEIVED = dt.datetime(2026, 1, 5, 9, 0)


def _row(doc_id, **kw):
    base = dict(
        member_id="SHP-1234567", provider_npi="1234567893", procedure_code="72148", diagnosis_code="M54.16",
        date_of_service=DOS, clinical_justification=JUST, urgency="Standard", service_category="Advanced Imaging",
        member_id_confidence=0.99, provider_npi_confidence=0.99, procedure_code_confidence=0.99,
        diagnosis_code_confidence=0.99, received_at=RECEIVED,
    )
    base.update(kw)
    return (doc_id, *base.values())


@pytest.fixture
def routed(spark):
    rows = [
        _row("fast"),
        _row("no_auth", procedure_code="99213", diagnosis_code="I10", service_category="Other"),
        _row("bad_npi", provider_npi="1234567890"),
        _row("bad_icd", diagnosis_code="Z99.999"),
        _row("short_just", clinical_justification="See attached."),
        _row("unknown_code", procedure_code="99999"),
        _row("bad_member", member_id="12345"),
        _row("urgent", urgency="Expedited"),
        _row("high_cost", procedure_code="27447", diagnosis_code="M17.11", service_category="Surgery"),
        _row("mismatch", service_category="Surgery"),
        _row("low_conf", provider_npi_confidence=0.4),
    ]
    procs, icd = reference_dataframes(spark)
    df = route_requests(validate_requests(spark.createDataFrame(rows, COLS), procs, icd))
    return {r.doc_id: r for r in df.collect()}


@pytest.mark.parametrize(
    "doc_id,route",
    [
        ("fast", "FAST_TRACK"),
        ("no_auth", "NOT_REQUIRED"),
        ("bad_npi", "PEND_MISSING_INFO"),
        ("bad_icd", "PEND_MISSING_INFO"),
        ("short_just", "PEND_MISSING_INFO"),
        ("unknown_code", "PEND_MISSING_INFO"),
        ("bad_member", "PEND_MISSING_INFO"),
        ("urgent", "CLINICAL_REVIEW"),
        ("high_cost", "CLINICAL_REVIEW"),
        ("mismatch", "CLINICAL_REVIEW"),
        ("low_conf", "CLINICAL_REVIEW"),
    ],
)
def test_routes(routed, doc_id, route):
    assert routed[doc_id].route == route


def test_issues_and_reasons(routed):
    assert routed["fast"].issues == []
    assert routed["bad_npi"].issues == ["provider NPI missing or fails check digit"]
    assert "not a valid ICD-10" in routed["bad_icd"].route_reason
    assert "expedited request" in routed["urgent"].route_reason
    assert "high-cost service" in routed["high_cost"].route_reason
    assert "AI category differs" in routed["mismatch"].route_reason


def test_decision_deadlines(routed):
    assert routed["urgent"].sla_hours == 72
    assert routed["urgent"].decision_due_at == RECEIVED + dt.timedelta(hours=72)
    assert routed["fast"].decision_due_at == RECEIVED + dt.timedelta(days=7)
