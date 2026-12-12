"""Evaluation metrics against ground truth."""

import pandas as pd
import pytest

from priorauth.evaluation import field_accuracy, label_metrics, normalize, straight_through_rate


@pytest.mark.parametrize(
    "value,kind,expected",
    [
        (" shp-123 4567", "id", "SHP-1234567"),
        ("123-456-7893", "digits", "1234567893"),
        ("January 20, 2026", "date", "2026-01-20"),
        ("2026-01-20", "date", "2026-01-20"),
        ("garbage", "date", ""),
        ("Dr. Alan Smith, MD", "name", "alan smith"),
        (None, "id", ""),
        (float("nan"), "text", ""),
        ("Expedited", "text", "expedited"),
    ],
)
def test_normalize(value, kind, expected):
    assert normalize(value, kind) == expected


def test_field_accuracy_counts_missing_as_wrong():
    truth = pd.DataFrame({"doc_id": ["a", "b", "c"], "member_id": ["SHP-1", "SHP-2", "SHP-3"], "member_dob": ["1950-01-01"] * 3})
    pred = pd.DataFrame({"doc_id": ["a", "b"], "member_id": ["shp-1", "SHP-9"], "member_dob": ["January 1, 1950", "1950-01-01"]})
    acc = field_accuracy(pred, truth, ["member_id", "member_dob"]).set_index("field")
    assert acc.loc["member_id", "correct"] == 1
    assert acc.loc["member_dob", "correct"] == 2
    assert acc.loc["member_id", "n"] == 3


def test_label_metrics():
    m = label_metrics(["A", "A", "B", "B"], ["A", "B", "B", "B"]).set_index("label")
    assert m.loc["A", "precision"] == 1.0 and m.loc["A", "recall"] == 0.5
    assert m.loc["B", "precision"] == pytest.approx(2 / 3) and m.loc["B", "recall"] == 1.0
    assert m.loc["overall_accuracy", "precision"] == 0.75


def test_straight_through_rate():
    assert straight_through_rate(["FAST_TRACK", "NOT_REQUIRED", "CLINICAL_REVIEW", "PEND_MISSING_INFO"]) == 0.5
    assert straight_through_rate([]) == 0.0
