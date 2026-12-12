"""AI Function SQL contracts: schema grammar, version pins, incremental processing, safe literals."""

import json

import pytest

from priorauth import ai_sql
from priorauth.reference_data import SERVICE_CATEGORIES


def test_extraction_schema_follows_ai_extract_grammar():
    assert ai_sql.validate_user_schema(ai_sql.EXTRACTION_SCHEMA) == []
    assert "required" not in ai_sql.extraction_schema_json()
    assert json.loads(ai_sql.extraction_schema_json())["urgency"]["labels"] == ["Standard", "Expedited"]


def test_schema_validator_catches_mistakes():
    bad = {
        "a": {"type": "STRING"},
        "b": {"type": "string", "required": True},
        "c": {"type": "enum"},
        "d": {"type": "array", "items": {"type": "array"}},
    }
    errors = " ".join(ai_sql.validate_user_schema(bad))
    for token in ("root.a", "root.b", "root.c", "root.d"):
        assert token in errors


def test_category_labels_have_descriptions():
    labels = json.loads(ai_sql.category_labels_json())
    assert set(labels) == set(SERVICE_CATEGORIES)
    assert all(len(d) > 10 for d in labels.values())


def test_sql_string_escapes_quotes_and_backslashes():
    assert ai_sql.sql_string("it's") == "'it\\'s'"
    assert ai_sql.sql_string("a\\b") == "'a\\\\b'"


def test_sql_string_round_trips_in_spark(spark):
    s = "Crohn's disease \\ test"
    assert spark.sql(f"SELECT {ai_sql.sql_string(s)} AS v").first()[0] == s


def test_table_name_validation():
    assert ai_sql.table_name("main", "pa", "bronze") == "`main`.`pa`.`bronze`"
    with pytest.raises(ValueError):
        ai_sql.table_name("main", "pa; DROP TABLE x", "t")


def test_statements_pin_versions_and_are_incremental():
    parse = ai_sql.build_parse_sql("`c`.`s`.`bronze`", "`c`.`s`.`parsed`")
    assert "ai_parse_document(content, MAP('version', '2.0'))" in parse
    assert "LEFT ANTI JOIN `c`.`s`.`parsed`" in parse

    extract = ai_sql.build_extract_sql("`c`.`s`.`parsed`", "`c`.`s`.`ai`")
    assert extract.count("MAP('version', '2.1'") == 2
    assert "'enableConfidenceScores', 'true'" in extract
    assert "LEFT ANTI JOIN `c`.`s`.`ai`" in extract and "WHERE p.parse_ok" in extract

    mask = ai_sql.build_mask_sql("`c`.`s`.`parsed`", "`c`.`s`.`masked`")
    assert "ai_mask(p.full_text, array('person name'" in mask
