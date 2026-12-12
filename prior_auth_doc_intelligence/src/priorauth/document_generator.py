"""Synthetic prior-authorization request documents with ground truth.

Each request is rendered as either a structured fax *form* or a free-text provider *letter*,
saved as a text-layer PDF or as a slightly rotated grayscale PNG (simulating a scanned fax).
The generator also returns the ground truth for every field plus the expected routing decision,
so extraction and routing quality can be measured objectively. No real PHI is used.
"""

import random
import textwrap
from datetime import date, timedelta
from typing import Dict, List

from priorauth.npi import make_npi
from priorauth.reference_data import ICD10_CATALOG, INVALID_ICD10_CODES, PAYERS, procedure_lookup

SCENARIO_WEIGHTS = {
    "complete": 0.40,
    "urgent": 0.15,
    "invalid_npi": 0.10,
    "invalid_icd": 0.10,
    "missing_justification": 0.10,
    "no_auth_required": 0.15,
}

FIRST_NAMES = ["Jane", "Robert", "Maria", "James", "Linda", "Michael", "Patricia", "David", "Susan", "Carlos",
               "Aisha", "Wei", "Olivia", "Ethan", "Priya", "Samuel", "Grace", "Omar", "Hannah", "Lucas"]
LAST_NAMES = ["Sample", "Rivera", "Chen", "Johnson", "Okafor", "Patel", "Nguyen", "Schmidt", "Garcia", "Kowalski",
              "Brown", "Haddad", "Kim", "Lopez", "Andersen", "Murphy", "Silva", "Tanaka", "Wright", "Fischer"]
PROVIDERS = [
    ("Dr. Alan Smith, MD", "Lakeside Imaging Center"),
    ("Dr. Rachel Moore, DO", "Northgate Orthopedics"),
    ("Dr. Kenji Watanabe, MD", "Riverside Oncology Associates"),
    ("Dr. Fatima Noor, MD", "Summit Gastroenterology"),
    ("Dr. Peter Novak, MD", "Valley Sleep and Pulmonary Clinic"),
    ("Dr. Emily Carter, MD", "Harbor Family Medicine"),
]

JUSTIFICATIONS = {
    "Advanced Imaging": (
        "Patient reports {weeks} weeks of progressive symptoms despite conservative management including "
        "physical therapy and NSAIDs. Neurologic findings on exam. Imaging is required to guide treatment "
        "and to evaluate for structural pathology before specialist referral."
    ),
    "Surgery": (
        "Patient has failed {weeks} weeks of conservative therapy including injections, bracing and supervised "
        "physical therapy. Functional limitation documented with significant impact on activities of daily "
        "living. Surgical intervention is medically necessary."
    ),
    "Specialty Medication": (
        "Diagnosis confirmed by pathology and specialist evaluation. Patient has inadequate response to "
        "first-line therapy over {weeks} weeks. Requested biologic is guideline-recommended for this "
        "indication; dosing is weight based."
    ),
    "Durable Medical Equipment": (
        "Diagnosis confirmed by attended polysomnography / clinical evaluation. Device is required for home "
        "use; patient demonstrated adherence and benefit during a {weeks}-week trial period."
    ),
    "Rehabilitation Therapy": (
        "Patient presents with pain and reduced range of motion for {weeks} weeks. Skilled therapy is needed "
        "to restore function, with measurable goals and a planned course of 2-3 visits per week."
    ),
    "Other": (
        "Routine evaluation and follow-up for chronic condition management over the last {weeks} weeks. "
        "Services are part of the standard care plan."
    ),
}


def expected_route(scenario: str, cost_tier: str) -> str:
    """Independent statement of the business rules, used as the routing ground truth."""
    if scenario == "no_auth_required":
        return "NOT_REQUIRED"
    if scenario in ("invalid_npi", "invalid_icd", "missing_justification"):
        return "PEND_MISSING_INFO"
    if scenario == "urgent" or cost_tier == "high":
        return "CLINICAL_REVIEW"
    return "FAST_TRACK"


def scenario_plan(n: int, rng: random.Random) -> List[str]:
    """Stratified scenario assignment: exact quotas per scenario (remainder -> complete), shuffled."""
    plan = []
    for name, w in SCENARIO_WEIGHTS.items():
        if name != "complete":
            plan += [name] * int(round(w * n))
    plan = plan[:n] + ["complete"] * max(0, n - len(plan))
    rng.shuffle(plan)
    return plan


def generate_requests(n: int = 60, seed: int = 7, received_start: str = "2026-01-05") -> List[Dict]:
    """Generate ``n`` prior-authorization requests with full ground truth (deterministic per seed)."""
    rng = random.Random(seed)
    procs = procedure_lookup()
    auth_codes = [c for c, p in procs.items() if p["requires_auth"]]
    no_auth_codes = [c for c, p in procs.items() if not p["requires_auth"]]
    start = date.fromisoformat(received_start)
    requests = []
    for i, scenario in enumerate(scenario_plan(n, rng)):
        code = rng.choice(no_auth_codes if scenario == "no_auth_required" else auth_codes)
        proc = procs[code]
        icd = rng.choice(INVALID_ICD10_CODES) if scenario == "invalid_icd" else rng.choice(proc["diagnoses"])
        payer_name, prefix = rng.choice(PAYERS)
        provider_name, facility = rng.choice(PROVIDERS)
        npi = make_npi(str(rng.randint(1, 2)) + "".join(str(rng.randint(0, 9)) for _ in range(8)))
        if scenario == "invalid_npi":  # transcription error in the last digit
            npi = npi[:9] + str((int(npi[9]) + rng.randint(1, 9)) % 10)
        received = start + timedelta(days=i // 4)
        dob = date(rng.randint(1940, 2000), rng.randint(1, 12), rng.randint(1, 28))
        weeks = rng.randint(4, 16)
        justification = (
            "See attached." if scenario == "missing_justification" else JUSTIFICATIONS[proc["category"]].format(weeks=weeks)
        )
        requests.append(
            {
                "doc_id": f"PA-{i + 1:05d}",
                "scenario": scenario,
                "layout": rng.choice(["form", "letter"]),
                "file_format": "png" if rng.random() < 0.3 else "pdf",
                "payer_name": payer_name,
                "member_name": f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
                "member_id": f"{prefix}-{rng.randint(0, 9_999_999):07d}",
                "member_dob": dob.isoformat(),
                "provider_name": provider_name,
                "facility": facility,
                "provider_npi": npi,
                "procedure_code": code,
                "service_description": proc["description"],
                "service_category": proc["category"],
                "cost_tier": proc["cost_tier"],
                "diagnosis_code": icd,
                "diagnosis_description": ICD10_CATALOG.get(icd, "condition as documented in the clinical notes"),
                "received_date": received.isoformat(),
                "date_of_service": (received + timedelta(days=rng.randint(7, 30))).isoformat(),
                "urgency": "Expedited" if scenario == "urgent" else "Standard",
                "clinical_justification": justification,
                "expected_route": expected_route(scenario, proc["cost_tier"]),
            }
        )
    return requests


def _long_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def render_text(req: Dict) -> str:
    """Render the request as fax-form text or as a narrative provider letter."""
    just = textwrap.fill(req["clinical_justification"], width=82)
    urgent_banner = "*** EXPEDITED / URGENT REVIEW REQUESTED ***\n\n" if req["urgency"] == "Expedited" else ""
    if req["layout"] == "form":
        return (
            f"PRIOR AUTHORIZATION REQUEST FORM\n{req['payer_name']} - Utilization Management\n"
            f"Fax: (555) 010-2000      Received: {req['received_date']}\n\n{urgent_banner}"
            f"MEMBER INFORMATION\nMember Name: {req['member_name']}\nMember ID: {req['member_id']}\n"
            f"Date of Birth: {req['member_dob']}\n\n"
            f"PROVIDER INFORMATION\nRequesting Provider: {req['provider_name']}\nNPI: {req['provider_npi']}\n"
            f"Facility: {req['facility']}\n\n"
            f"SERVICE REQUESTED\nService: {req['service_description']}\nCPT/HCPCS Code: {req['procedure_code']}\n"
            f"Primary Diagnosis (ICD-10): {req['diagnosis_code']} - {req['diagnosis_description']}\n"
            f"Requested Date of Service: {req['date_of_service']}\nReview Type: {req['urgency']}\n\n"
            f"CLINICAL JUSTIFICATION\n{just}\n\n"
            f"Provider Signature: {req['provider_name']}      Date: {req['received_date']}"
        )
    urgency_line = "This is an URGENT request; please process as expedited.\n\n" if req["urgency"] == "Expedited" else ""
    return (
        f"{req['facility']}\n\n{_long_date(req['received_date'])}\n\n"
        f"{req['payer_name']}\nAttn: Utilization Management Department\n\n"
        f"RE: Request for prior authorization\nPatient: {req['member_name']}   Member ID: {req['member_id']}\n"
        f"Date of birth: {_long_date(req['member_dob'])}\n\n"
        f"To the Utilization Management team,\n\n{urgency_line}"
        + textwrap.fill(
            f"I am requesting authorization for {req['service_description'].lower()} "
            f"(code {req['procedure_code']}) for the patient named above, who has a diagnosis of "
            f"{req['diagnosis_description'].lower()} (ICD-10 {req['diagnosis_code']}). "
            f"The planned date of service is {_long_date(req['date_of_service'])}.",
            width=82,
        )
        + f"\n\n{just}\n\nThank you for your prompt review.\n\nSincerely,\n\n"
        f"{req['provider_name']}\nNPI {req['provider_npi']}\n{req['facility']}"
    )


def render_document(req: Dict, path: str, seed: int = 0) -> str:
    """Write one request as PDF (text layer) or rotated grayscale PNG (scanned fax). Returns path."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(8.5, 11))
    fig.text(0.07, 0.95, render_text(req), va="top", family="monospace", fontsize=9.5)
    if req["file_format"] == "pdf":
        fig.savefig(path, format="pdf")
        plt.close(fig)
        return path
    import io

    from PIL import Image

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=120)
    plt.close(fig)
    buf.seek(0)
    angle = random.Random(seed).uniform(-1.5, 1.5)
    img = Image.open(buf).convert("L").rotate(angle, expand=True, fillcolor=255)
    img.save(path, format="PNG")
    return path


def write_documents(requests: List[Dict], out_dir: str) -> List[str]:
    """Render every request into ``out_dir`` as <doc_id>.<pdf|png>."""
    import os

    os.makedirs(out_dir, exist_ok=True)
    return [
        render_document(r, os.path.join(out_dir, f"{r['doc_id']}.{r['file_format']}"), seed=i)
        for i, r in enumerate(requests)
    ]
