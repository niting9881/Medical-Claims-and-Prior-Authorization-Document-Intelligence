"""Flatten AI Function VARIANT output and standardize extracted values (Spark-native).

``variant_get`` is used instead of the ``:`` path syntax so the same code runs on Databricks and
on open-source Spark 4 in CI.
"""

from typing import List

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

DATE_FORMATS = ["yyyy-MM-dd", "MMMM d, yyyy", "MM/dd/yyyy", "M/d/yyyy"]


def flatten_ai_output(df: DataFrame, fields: List[str]) -> DataFrame:
    """Turn ai_extract v2.1 / ai_classify v2.1 VARIANTs into typed columns.

    For each field: ``<field>`` (string value) and ``<field>_confidence`` (double).
    Also: ``service_category``, ``service_category_confidence``, ``extraction_error``.
    """
    cols = [F.col("doc_id")]
    for f in fields:
        cols.append(F.expr(f"variant_get(extraction, '$.response.{f}.value', 'string')").alias(f))
        cols.append(F.expr(f"variant_get(extraction, '$.response.{f}.confidence_score', 'double')").alias(f"{f}_confidence"))
    cols += [
        F.expr("variant_get(classification, '$.response[0].value', 'string')").alias("service_category"),
        F.expr("variant_get(classification, '$.response[0].confidence_score', 'double')").alias("service_category_confidence"),
        F.expr("variant_get(extraction, '$.error_message', 'string')").alias("extraction_error"),
    ]
    return df.select(*cols)


def parse_flexible_date(col: Column) -> Column:
    """First successful parse among common formats; NULL if none match (never raises under ANSI)."""
    s = F.trim(col)
    return F.coalesce(*[F.to_date(F.try_to_timestamp(s, F.lit(fmt))) for fmt in DATE_FORMATS])


def standardize_fields(df: DataFrame) -> DataFrame:
    """Canonical formats for codes, identifiers, dates and names."""
    def up(c):
        return F.upper(F.regexp_replace(F.trim(F.col(c)), r"\s+", ""))

    return (
        df.withColumn("member_id", up("member_id"))
        .withColumn("provider_npi", F.regexp_replace(F.col("provider_npi"), r"\D", ""))
        .withColumn(
            "procedure_code",  # CPT: 5 digits or 4 digits + letter; HCPCS Level II: letter + 4 digits
            F.regexp_extract(
                F.regexp_replace(up("procedure_code"), r"(CPT|HCPCS|CODE)[:#]?", ""),
                r"([A-Z][0-9]{4}|[0-9]{4}[0-9A-Z])",
                1,
            ),
        )
        .withColumn(
            "diagnosis_code",
            F.regexp_extract(F.upper(F.trim(F.col("diagnosis_code"))), r"^([A-Z][0-9][0-9A-Z](\.[0-9A-Z]{1,4})?)", 1),
        )
        .withColumn("member_dob", parse_flexible_date(F.col("member_dob")))
        .withColumn("date_of_service", parse_flexible_date(F.col("date_of_service")))
        .withColumn("urgency", F.when(F.lower(F.col("urgency")).isin("expedited", "urgent"), "Expedited").otherwise("Standard"))
        .withColumn("member_name", F.trim(F.regexp_replace(F.col("member_name"), r"\s+", " ")))
        .withColumn("clinical_justification", F.trim(F.col("clinical_justification")))
        .replace("", None, subset=["member_id", "provider_npi", "procedure_code", "diagnosis_code"])
    )
