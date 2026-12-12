"""Prior authorization document intelligence package.

Modules
-------
reference_data      CPT/HCPCS and ICD-10 reference catalogs, payers, service categories.
document_generator  Synthetic prior-authorization requests (PDF forms, letters, faxed PNGs) + ground truth.
ai_sql              SQL builders for ai_parse_document / ai_extract / ai_classify / ai_mask.
transformations     Flatten AI VARIANT output and standardize extracted values.
validation          Business-rule checks (NPI Luhn, code catalogs, completeness) and routing decisions.
evaluation          Field-level extraction accuracy, classification and routing metrics vs ground truth.
"""

__version__ = "1.0.0"
