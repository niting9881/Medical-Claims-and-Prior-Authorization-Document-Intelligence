"""Flattening AI VARIANT output and standardizing extracted values."""

import datetime as dt
import json

from pyspark.sql import functions as F

from priorauth.transformations import flatten_ai_output, standardize_fields


def _variant_row(spark, extraction: dict, classification: dict):
    df = spark.createDataFrame([("PA-1", json.dumps(extraction), json.dumps(classification))], "doc_id string, e string, c string")
    return df.select("doc_id", F.expr("parse_json(e)").alias("extraction"), F.expr("parse_json(c)").alias("classification"))


def test_flatten_ai_output_v21_contract(spark):
    extraction = {
        "response": {
            "member_id": {"value": "SHP-1234567", "confidence_score": 0.98},
            "provider_npi": {"value": None, "confidence_score": 0.2},
        },
        "metadata": {"version": "2.1"},
        "error_message": None,
    }
    classification = {"response": [{"value": "Surgery", "confidence_score": 0.91}], "error_message": None}
    row = flatten_ai_output(_variant_row(spark, extraction, classification), ["member_id", "provider_npi", "urgency"]).first()
    assert row.member_id == "SHP-1234567" and row.member_id_confidence == 0.98
    assert row.provider_npi is None and row.provider_npi_confidence == 0.2
    assert row.urgency is None and row.urgency_confidence is None  # field absent
    assert row.service_category == "Surgery" and row.service_category_confidence == 0.91
    assert row.extraction_error is None


def test_standardize_fields(spark):
    cols = "member_id string, provider_npi string, procedure_code string, diagnosis_code string, member_dob string, date_of_service string, urgency string, member_name string, clinical_justification string"
    rows = [
        (" shp-1234567 ", "123-456-7893", "CPT 72148", "m54.16 - Radiculopathy", "March 14, 1958", "2026-01-20", "URGENT", "Jane   Sample", "  text  "),
        ("", "", "", "", "not a date", "01/22/2026", "standard", "Bob", None),
    ]
    out = standardize_fields(spark.createDataFrame(rows, cols)).collect()
    a, b = out[0], out[1]
    assert a.member_id == "SHP-1234567" and a.provider_npi == "1234567893"
    assert a.procedure_code == "72148" and a.diagnosis_code == "M54.16"
    assert a.member_dob == dt.date(1958, 3, 14) and a.date_of_service == dt.date(2026, 1, 20)
    assert a.urgency == "Expedited" and a.member_name == "Jane Sample" and a.clinical_justification == "text"
    assert b.member_id is None and b.provider_npi is None and b.procedure_code is None and b.diagnosis_code is None
    assert b.member_dob is None and b.date_of_service == dt.date(2026, 1, 22) and b.urgency == "Standard"
