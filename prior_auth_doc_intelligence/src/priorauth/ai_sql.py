"""SQL builders for Databricks AI Functions.

The AI calls run in SQL (ai_parse_document -> ai_extract / ai_classify, ai_mask). Building the
statements here keeps prompts, schemas and version pins under version control and unit test.
Every statement is incremental: it only processes documents that are not in the target yet,
so each document is sent to a model exactly once (cost control and stable, stored outputs).
"""

import json
import re
from typing import Dict, List

from priorauth.reference_data import SERVICE_CATEGORIES

ALLOWED_SCHEMA_TYPES = {"string", "integer", "number", "boolean", "enum", "array", "object"}
ALLOWED_SCHEMA_KEYWORDS = {"type", "description", "items", "properties", "labels"}

EXTRACTION_SCHEMA: Dict[str, dict] = {
    "member_name": {"type": "string", "description": "Full name of the patient / health plan member"},
    "member_id": {"type": "string", "description": "Health plan member ID exactly as written, e.g. SHP-1234567"},
    "member_dob": {"type": "string", "description": "Member date of birth in YYYY-MM-DD format"},
    "payer_name": {"type": "string", "description": "Name of the health plan the request is sent to"},
    "provider_name": {"type": "string", "description": "Name of the requesting physician"},
    "provider_npi": {"type": "string", "description": "10-digit National Provider Identifier (NPI) of the requesting provider"},
    "procedure_code": {"type": "string", "description": "Requested CPT or HCPCS code, 5 characters, e.g. 72148 or J1745"},
    "service_description": {"type": "string", "description": "Short description of the requested service"},
    "diagnosis_code": {"type": "string", "description": "Primary ICD-10-CM diagnosis code only, without description, e.g. M54.16"},
    "date_of_service": {"type": "string", "description": "Requested / planned date of service in YYYY-MM-DD format"},
    "urgency": {
        "type": "enum",
        "labels": ["Standard", "Expedited"],
        "description": "Expedited if the request says urgent, expedited or STAT; otherwise Standard",
    },
    "clinical_justification": {
        "type": "string",
        "description": "The clinical justification / medical necessity text written by the provider, verbatim",
    },
}
EXTRACTION_FIELDS: List[str] = list(EXTRACTION_SCHEMA)

EXTRACTION_INSTRUCTIONS = (
    "These are prior authorization requests sent by healthcare providers to a health plan, either as fax "
    "forms or letters. Extract values exactly as written. Return dates as YYYY-MM-DD. Return codes without "
    "descriptions. If a value is not present, return null."
)
CLASSIFY_INSTRUCTIONS = (
    "Classify the prior authorization request by the type of service being requested (not by the diagnosis)."
)
MASK_LABELS = ["person name", "date of birth", "health plan member id", "phone number", "street address"]


def validate_user_schema(schema: dict, path: str = "root") -> List[str]:
    """Check an ai_extract user schema against its grammar; return a list of problems (empty = valid)."""
    errors = []
    for name, spec in schema.items():
        where = f"{path}.{name}"
        if not isinstance(spec, dict):
            errors.append(f"{where}: spec must be an object")
            continue
        bad = set(spec) - ALLOWED_SCHEMA_KEYWORDS
        if bad:
            errors.append(f"{where}: unsupported keyword(s) {sorted(bad)}")
        t = spec.get("type")
        if t not in ALLOWED_SCHEMA_TYPES:
            errors.append(f"{where}: unsupported type {t!r}")
        if t == "enum" and not spec.get("labels"):
            errors.append(f"{where}: enum needs non-empty labels")
        if t == "object":
            errors += validate_user_schema(spec.get("properties") or {}, where)
        if t == "array":
            items = spec.get("items")
            if not isinstance(items, dict):
                errors.append(f"{where}: array needs an items object")
            elif items.get("type") == "array":
                errors.append(f"{where}: nested arrays are not supported")
    return errors


def sql_string(value: str) -> str:
    """Render a Python string as a safe Spark SQL string literal."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def table_name(catalog: str, schema: str, table: str) -> str:
    """Validated, back-quoted three-level name (prevents SQL injection through parameters)."""
    for part in (catalog, schema, table):
        if not re.fullmatch(r"[A-Za-z0-9_]+", part or ""):
            raise ValueError(f"Invalid identifier: {part!r}")
    return f"`{catalog}`.`{schema}`.`{table}`"


def extraction_schema_json() -> str:
    return json.dumps(EXTRACTION_SCHEMA)


def category_labels_json() -> str:
    return json.dumps(SERVICE_CATEGORIES)


def build_parse_sql(bronze: str, target: str) -> str:
    """Parse new documents once with ai_parse_document v2.0 and store the VARIANT plus flattened text."""
    return f"""
INSERT INTO {target}
WITH todo AS (
  SELECT b.doc_id, b.path, b.content
  FROM {bronze} b
  LEFT ANTI JOIN {target} t ON b.doc_id = t.doc_id
),
parsed AS (
  SELECT doc_id, path, ai_parse_document(content, MAP('version', '2.0')) AS parsed FROM todo
)
SELECT
  doc_id,
  path,
  parsed,
  concat_ws('\\n', transform(try_cast(parsed:document:elements AS ARRAY<VARIANT>),
                            e -> try_cast(e:content AS STRING))) AS full_text,
  size(try_cast(parsed:document:pages AS ARRAY<VARIANT>)) AS n_pages,
  is_variant_null(parsed:error_status) OR parsed:error_status IS NULL AS parse_ok,
  current_timestamp() AS parsed_at
FROM parsed
"""


def build_extract_sql(parsed_table: str, target: str) -> str:
    """ai_extract (typed schema, confidence scores) + ai_classify (described labels) on the parsed VARIANT."""
    extract_opts = (
        f"MAP('version', '2.1', 'instructions', {sql_string(EXTRACTION_INSTRUCTIONS)}, "
        f"'enableConfidenceScores', 'true')"
    )
    classify_opts = (
        f"MAP('version', '2.1', 'instructions', {sql_string(CLASSIFY_INSTRUCTIONS)}, "
        f"'enableConfidenceScores', 'true')"
    )
    return f"""
INSERT INTO {target}
WITH todo AS (
  SELECT p.doc_id, p.parsed
  FROM {parsed_table} p
  LEFT ANTI JOIN {target} t ON p.doc_id = t.doc_id
  WHERE p.parse_ok
)
SELECT
  doc_id,
  ai_extract(parsed, {sql_string(extraction_schema_json())}, {extract_opts}) AS extraction,
  ai_classify(parsed, {sql_string(category_labels_json())}, {classify_opts}) AS classification,
  current_timestamp() AS extracted_at
FROM todo
"""


def build_mask_sql(parsed_table: str, target: str) -> str:
    """De-identify the parsed text with ai_mask so it can be shared for analytics / model development."""
    labels = ", ".join(sql_string(x) for x in MASK_LABELS)
    return f"""
INSERT INTO {target}
SELECT
  p.doc_id,
  ai_mask(p.full_text, array({labels})) AS masked_text,
  current_timestamp() AS masked_at
FROM {parsed_table} p
LEFT ANTI JOIN {target} t ON p.doc_id = t.doc_id
WHERE p.parse_ok
"""
