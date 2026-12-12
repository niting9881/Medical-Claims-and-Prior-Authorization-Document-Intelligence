"""Reference catalogs and NPI check digit (Python and Spark implementations agree)."""

import pytest
from pyspark.sql import functions as F

from priorauth.npi import is_valid_npi, make_npi, npi_check_digit
from priorauth.reference_data import (
    ICD10_CATALOG,
    INVALID_ICD10_CODES,
    PROCEDURE_CATALOG,
    SERVICE_CATEGORIES,
    reference_dataframes,
)
from priorauth.validation import npi_is_valid_col


def test_catalog_integrity():
    codes = [p[0] for p in PROCEDURE_CATALOG]
    assert len(codes) == len(set(codes))
    for code, _, category, requires_auth, tier, dx in PROCEDURE_CATALOG:
        assert category in SERVICE_CATEGORIES
        assert tier in ("standard", "high")
        assert all(d in ICD10_CATALOG for d in dx), f"{code} references unknown ICD-10"
    assert not set(INVALID_ICD10_CODES) & set(ICD10_CATALOG)
    assert any(not p[3] for p in PROCEDURE_CATALOG), "need codes that do not require auth"


def test_reference_dataframes(spark):
    procs, icd = reference_dataframes(spark)
    assert procs.count() == len(PROCEDURE_CATALOG)
    assert icd.count() == len(ICD10_CATALOG)


def test_npi_python_known_value():
    assert npi_check_digit("123456789") == 3  # CMS published example
    assert is_valid_npi("1234567893")
    assert not is_valid_npi("1234567890")
    assert not is_valid_npi("123")
    assert not is_valid_npi(None)
    assert is_valid_npi("123-456-7893")  # punctuation ignored
    with pytest.raises(ValueError):
        npi_check_digit("12ab")


def test_npi_spark_matches_python(spark):
    samples = [make_npi(f"1{i:08d}") for i in range(0, 900, 37)]
    samples += [s[:9] + str((int(s[9]) + 1) % 10) for s in samples[:10]]  # corrupt check digits
    samples += ["1234567893", "3234567893", "12345", "", None]
    rows = spark.createDataFrame([(s,) for s in samples], "npi string").withColumn("ok", npi_is_valid_col(F.col("npi"))).collect()
    for r in rows:
        assert r.ok == is_valid_npi(r.npi), r.npi
