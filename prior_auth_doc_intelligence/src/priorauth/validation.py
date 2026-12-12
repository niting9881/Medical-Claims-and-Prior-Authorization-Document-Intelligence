"""Business-rule validation and routing of extracted prior-authorization requests (Spark-native).

AI extracts the data; deterministic, auditable rules decide what happens next. Each check is a
boolean column, failed checks are collected into ``issues``, and ``route_requests`` assigns one
of four queues with a reason and a regulatory decision deadline (CMS-0057-F: 72 hours for
expedited, 7 calendar days for standard requests).
"""

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

from priorauth.reference_data import MEMBER_ID_PATTERN

MIN_JUSTIFICATION_CHARS = 40
LOW_CONFIDENCE_THRESHOLD = 0.70
CONFIDENCE_FIELDS = ["member_id", "provider_npi", "procedure_code", "diagnosis_code"]
SLA_HOURS = {"Expedited": 72, "Standard": 168}

ROUTES = ["NOT_REQUIRED", "PEND_MISSING_INFO", "CLINICAL_REVIEW", "FAST_TRACK"]

# check column -> issue message raised when the check fails
CHECKS = {
    "chk_member_id": "member_id missing or malformed",
    "chk_npi": "provider NPI missing or fails check digit",
    "chk_procedure_known": "procedure code missing or not in catalog",
    "chk_diagnosis_known": "diagnosis code missing or not a valid ICD-10 code",
    "chk_date_of_service": "date of service missing",
    "chk_justification": "clinical justification missing or too short",
}


def npi_is_valid_col(col: Column) -> Column:
    """Spark-native NPI Luhn check (prefix 80840 adds 24), equivalent to ``npi.is_valid_npi``."""
    s = F.regexp_replace(F.coalesce(col, F.lit("")), r"\D", "")
    digits = F.transform(F.split(F.substring(s, 1, 9), ""), lambda x: x.cast("int"))
    weighted = F.transform(
        digits,
        lambda d, i: F.when(i % 2 == 0, F.when(d * 2 > 9, d * 2 - 9).otherwise(d * 2)).otherwise(d),
    )
    total = F.aggregate(weighted, F.lit(24), lambda acc, x: acc + x)
    check = (F.lit(10) - total % 10) % 10
    valid = (
        (F.length(s) == 10)
        & F.substring(s, 1, 1).isin("1", "2")
        & (check == F.substring(s, 10, 1).cast("int"))
    )
    return F.coalesce(valid, F.lit(False))


def validate_requests(df: DataFrame, procedures: DataFrame, icd10: DataFrame) -> DataFrame:
    """Join catalogs and add one boolean column per rule plus an ``issues`` array."""
    out = (
        df.join(procedures, on="procedure_code", how="left")
        .join(icd10.withColumn("_icd_known", F.lit(True)), on="diagnosis_code", how="left")
        .withColumn("chk_member_id", F.coalesce(F.col("member_id").rlike(MEMBER_ID_PATTERN), F.lit(False)))
        .withColumn("chk_npi", npi_is_valid_col(F.col("provider_npi")))
        .withColumn("chk_procedure_known", F.col("catalog_category").isNotNull())
        .withColumn("chk_diagnosis_known", F.coalesce(F.col("_icd_known"), F.lit(False)))
        .withColumn("chk_date_of_service", F.col("date_of_service").isNotNull())
        .withColumn(
            "chk_justification",
            F.length(F.coalesce(F.col("clinical_justification"), F.lit(""))) >= MIN_JUSTIFICATION_CHARS,
        )
        .withColumn(
            "category_matches_catalog",
            F.coalesce(F.col("service_category") == F.col("catalog_category"), F.lit(False)),
        )
        .withColumn(
            "min_key_confidence",
            F.least(*[F.coalesce(F.col(f"{c}_confidence"), F.lit(1.0)) for c in CONFIDENCE_FIELDS]),
        )
        .drop("_icd_known")
    )
    issues = F.array(*[F.when(~F.col(c), F.lit(msg)) for c, msg in CHECKS.items()])
    return out.withColumn("issues", F.filter(issues, lambda x: x.isNotNull()))


def route_requests(df: DataFrame, low_confidence_threshold: float = LOW_CONFIDENCE_THRESHOLD) -> DataFrame:
    """Assign a queue, a human-readable reason and the decision deadline."""
    not_required = F.col("chk_procedure_known") & ~F.coalesce(F.col("requires_auth"), F.lit(True))
    missing_info = F.size("issues") > 0
    expedited = F.col("urgency") == "Expedited"
    high_cost = F.col("cost_tier") == "high"
    mismatch = ~F.col("category_matches_catalog")
    low_conf = F.col("min_key_confidence") < low_confidence_threshold

    route = (
        F.when(not_required, "NOT_REQUIRED")
        .when(missing_info, "PEND_MISSING_INFO")
        .when(expedited | high_cost | mismatch | low_conf, "CLINICAL_REVIEW")
        .otherwise("FAST_TRACK")
    )
    reason = (
        F.when(not_required, F.lit("service does not require prior authorization"))
        .when(missing_info, F.array_join(F.col("issues"), "; "))
        .otherwise(
            F.concat_ws(
                "; ",
                F.when(expedited, F.lit("expedited request")),
                F.when(high_cost, F.lit("high-cost service")),
                F.when(mismatch, F.lit("AI category differs from catalog")),
                F.when(low_conf, F.lit("low extraction confidence")),
            )
        )
    )
    sla = F.when(expedited, F.lit(SLA_HOURS["Expedited"])).otherwise(F.lit(SLA_HOURS["Standard"]))
    return (
        df.withColumn("route", route)
        .withColumn("route_reason", F.when(F.col("route") == "FAST_TRACK", F.lit("complete, standard-cost, high confidence")).otherwise(reason))
        .withColumn("sla_hours", sla)
        .withColumn("decision_due_at", F.col("received_at") + F.make_interval(hours=sla))
    )
