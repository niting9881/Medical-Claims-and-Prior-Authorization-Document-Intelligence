# Medical Claims and Prior Authorization Document Intelligence

Turns faxed and mailed prior-authorization (PA) requests (PDFs and scanned images) into validated, routed work items on Databricks, using SQL AI Functions, deterministic business rules and evaluation against ground truth. Portfolio Project 3 (low complexity).

## Problem

Health plans receive prior-authorization requests as faxes, scanned forms and provider letters, and intake staff re-key them by hand. CMS-0057-F requires decisions within 72 hours (expedited) and 7 calendar days (standard). This project automates intake. The AI reads and extracts; rules validate and route; humans decide. Nothing is auto-approved or denied.

## Architecture

```
landing volume (PDF/PNG) -> Auto Loader -> bronze_documents
  -> ai_parse_document v2.0 -> silver_parsed_documents --ai_mask--> gold_documents_deidentified
  -> ai_extract v2.1 + ai_classify v2.1 -> silver_ai_extractions -> silver_prior_auth_fields
  -> rules (NPI Luhn, CPT/HCPCS + ICD-10 catalogs, completeness) -> gold_prior_auth_requests
  -> evaluation vs ground_truth_labels -> eval_* tables + MLflow run
```

Each AI function call is incremental (`LEFT ANTI JOIN` on the target), so every document is sent to each model only once and the outputs are stored.

## Tech stack

| Area | Technology |
| --- | --- |
| Governance and storage | Unity Catalog, volumes, Delta |
| Ingestion | Auto Loader (`binaryFile`, `availableNow`) |
| Document AI | `ai_parse_document`, `ai_extract`, `ai_classify`, `ai_mask` |
| Rules | PySpark (Spark-native NPI check digit, catalog joins, routing) |
| Evaluation | pandas, MLflow |
| Testing | pytest |
| CI/CD | Declarative Automation Bundles, Lakeflow Jobs (serverless), GitHub Actions |

## Repository layout

```
.github/workflows/ci-cd.yml
prior_auth_doc_intelligence/
  databricks.yml
  resources/prior_auth_pipeline.job.yml
  src/priorauth/      reference_data, npi, document_generator, ai_sql, transformations, validation, evaluation
  tests/              one test file per module (50 tests)
  notebooks/          prior_auth_document_intelligence (walkthrough), run_unit_tests
  pyproject.toml, requirements-dev.txt
```

## Results (60 synthetic documents: 36 PDFs, 24 scanned PNGs)

| Metric | Result |
| --- | --- |
| Ingested / parsed / extracted | 60 / 60 / 60, 0 AI errors |
| Key-field extraction accuracy (8 fields) | 100% |
| Service-category accuracy | 100% |
| Routing agreement with ground truth | 96.7% (58/60) |
| Straight-through rate | 38.3% |
| De-identification leaks | 0 / 60 |
| Unit tests | 50 passed |

Both routing errors were letters whose justification was only "See attached." `ai_extract` returned the request sentence as the justification, with high confidence. Confidence scores alone are therefore not a safeguard; rules and ground-truth evaluation caught the error. Because the data is synthetic and the documents are single-page, real faxes will score lower.

## Run it

```bash
cd prior_auth_doc_intelligence
pip install -r requirements-dev.txt && pytest            # local tests (needs Java 17)
databricks bundle validate -t dev
databricks bundle deploy -t dev
databricks bundle run prior_auth_pipeline -t dev
```

Before sharing, replace the default `catalog` in `databricks.yml`. The CI deploy jobs need the GitHub secrets `DATABRICKS_HOST`, `DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET` (service principal OAuth M2M).
