"""Reference data: procedure catalog (CPT/HCPCS), ICD-10-CM diagnoses, payers and service categories.

A small, curated subset of real public code sets, enough to demonstrate catalog validation.
In production these tables come from licensed code-set feeds and the payer's auth-required list.
"""

from typing import Tuple

SERVICE_CATEGORIES = {
    "Advanced Imaging": "MRI, CT, PET or nuclear medicine scans",
    "Surgery": "Inpatient or outpatient surgical procedures such as arthroplasty, arthroscopy or bariatric surgery",
    "Specialty Medication": "Infused or injected specialty drugs billed with HCPCS J-codes (e.g. rituximab, infliximab)",
    "Durable Medical Equipment": "Medical equipment for home use such as CPAP, BiPAP or power wheelchairs",
    "Rehabilitation Therapy": "Physical, occupational or speech therapy evaluations and treatment sessions",
    "Other": "Routine services: office visits, laboratory panels, plain X-rays and anything else",
}

# code, description, category, requires_auth, cost_tier, typical diagnoses
PROCEDURE_CATALOG = [
    ("72148", "MRI lumbar spine without contrast", "Advanced Imaging", True, "standard", ["M54.16", "M51.26"]),
    ("70553", "MRI brain without and with contrast", "Advanced Imaging", True, "standard", ["G35", "R51.9"]),
    ("74177", "CT abdomen and pelvis with contrast", "Advanced Imaging", True, "standard", ["R10.9", "K50.90"]),
    ("78815", "PET/CT imaging, skull base to mid-thigh", "Advanced Imaging", True, "high", ["C83.30", "C34.90"]),
    ("27447", "Total knee arthroplasty", "Surgery", True, "high", ["M17.11", "M17.12"]),
    ("29881", "Knee arthroscopy with medial meniscectomy", "Surgery", True, "high", ["S83.241A", "M23.221"]),
    ("63030", "Lumbar laminotomy with decompression", "Surgery", True, "high", ["M51.26", "M54.16"]),
    ("43644", "Laparoscopic gastric bypass", "Surgery", True, "high", ["E66.01"]),
    ("J9312", "Rituximab injection, 10 mg", "Specialty Medication", True, "high", ["C83.30"]),
    ("J1745", "Infliximab injection, 10 mg", "Specialty Medication", True, "high", ["K50.90"]),
    ("J0897", "Denosumab injection, 1 mg", "Specialty Medication", True, "high", ["M81.0"]),
    ("E0601", "Continuous positive airway pressure (CPAP) device", "Durable Medical Equipment", True, "standard", ["G47.33"]),
    ("E0470", "Bi-level respiratory assist device (BiPAP)", "Durable Medical Equipment", True, "standard", ["G47.33", "J44.9"]),
    ("K0823", "Power wheelchair, group 2 standard", "Durable Medical Equipment", True, "standard", ["G35", "G12.21"]),
    ("97110", "Therapeutic exercise, each 15 minutes", "Rehabilitation Therapy", True, "standard", ["M54.16", "M17.11"]),
    ("97161", "Physical therapy evaluation, low complexity", "Rehabilitation Therapy", True, "standard", ["M54.16", "S83.241A"]),
    ("99213", "Office visit, established patient, low complexity", "Other", False, "standard", ["I10", "J18.9"]),
    ("71046", "Chest X-ray, 2 views", "Other", False, "standard", ["J18.9"]),
    ("80053", "Comprehensive metabolic panel", "Other", False, "standard", ["I10", "E66.01"]),
]

ICD10_CATALOG = {
    "M54.16": "Radiculopathy, lumbar region",
    "M51.26": "Other intervertebral disc displacement, lumbar region",
    "G35": "Multiple sclerosis",
    "R51.9": "Headache, unspecified",
    "R10.9": "Unspecified abdominal pain",
    "K50.90": "Crohn disease, unspecified, without complications",
    "C83.30": "Diffuse large B-cell lymphoma, unspecified site",
    "C34.90": "Malignant neoplasm of unspecified part of bronchus or lung",
    "M17.11": "Unilateral primary osteoarthritis, right knee",
    "M17.12": "Unilateral primary osteoarthritis, left knee",
    "S83.241A": "Other tear of medial meniscus, current injury, right knee, initial encounter",
    "M23.221": "Derangement of posterior horn of medial meniscus due to old tear, right knee",
    "E66.01": "Morbid (severe) obesity due to excess calories",
    "M81.0": "Age-related osteoporosis without current pathological fracture",
    "G47.33": "Obstructive sleep apnea",
    "J44.9": "Chronic obstructive pulmonary disease, unspecified",
    "G12.21": "Amyotrophic lateral sclerosis",
    "I10": "Essential (primary) hypertension",
    "J18.9": "Pneumonia, unspecified organism",
}

# Codes that look plausible but are not valid / not in the catalog (used to simulate errors)
INVALID_ICD10_CODES = ["M54.99", "Z99.999", "K50.95X", "R51.0Q"]

PAYERS = [
    ("Sunrise Health Plan", "SHP"),
    ("Evergreen Medicare Advantage", "EMA"),
    ("Lakeside Community Medicaid", "LCM"),
]

MEMBER_ID_PATTERN = r"^[A-Z]{3}-[0-9]{7}$"


def procedure_lookup() -> dict:
    """code -> dict(description, category, requires_auth, cost_tier, diagnoses)."""
    return {
        c: {"description": d, "category": cat, "requires_auth": ra, "cost_tier": tier, "diagnoses": dx}
        for c, d, cat, ra, tier, dx in PROCEDURE_CATALOG
    }


def reference_dataframes(spark) -> Tuple:
    """Return (procedures_df, icd10_df) Spark DataFrames for catalog validation joins."""
    procedures = spark.createDataFrame(
        [(c, d, cat, ra, tier) for c, d, cat, ra, tier, _ in PROCEDURE_CATALOG],
        "procedure_code string, procedure_description string, catalog_category string, requires_auth boolean, cost_tier string",
    )
    icd = spark.createDataFrame(list(ICD10_CATALOG.items()), "diagnosis_code string, diagnosis_description string")
    return procedures, icd
