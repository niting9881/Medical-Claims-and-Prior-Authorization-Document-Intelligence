"""Evaluation of extraction, classification and routing against ground truth (pure pandas)."""

import re
from typing import Dict, Iterable

import pandas as pd

FIELD_KINDS: Dict[str, str] = {
    "member_name": "name",
    "member_id": "id",
    "member_dob": "date",
    "provider_npi": "digits",
    "procedure_code": "id",
    "diagnosis_code": "id",
    "date_of_service": "date",
    "urgency": "text",
}


def normalize(value, kind: str) -> str:
    """Canonical string for comparison; missing values become ''."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    s = str(value).strip()
    if kind == "id":
        return re.sub(r"\s+", "", s).upper()
    if kind == "digits":
        return re.sub(r"\D", "", s)
    if kind == "date":
        ts = pd.to_datetime(s, errors="coerce")
        return "" if pd.isna(ts) else ts.date().isoformat()
    if kind == "name":
        s = re.sub(r"(?i)\b(dr|mr|mrs|ms)\.?\s+", "", s)
        s = re.sub(r",?\s*(md|do|np|pa)\.?$", "", s, flags=re.I)
        return re.sub(r"[^a-z ]", "", s.lower()).strip()
    return s.lower()


def field_accuracy(pred: pd.DataFrame, truth: pd.DataFrame, fields: Iterable[str], key: str = "doc_id") -> pd.DataFrame:
    """Exact-match accuracy per field after normalization. Missing predictions count as wrong."""
    merged = truth.merge(pred, on=key, how="left", suffixes=("_true", "_pred"))
    rows = []
    for f in fields:
        kind = FIELD_KINDS.get(f, "text")
        t = merged[f"{f}_true"].map(lambda v: normalize(v, kind))
        p = merged[f"{f}_pred"].map(lambda v: normalize(v, kind))
        correct = int((t == p).sum())
        rows.append({"field": f, "n": len(merged), "correct": correct, "accuracy": correct / len(merged) if len(merged) else 0.0})
    return pd.DataFrame(rows)


def label_metrics(y_true: Iterable, y_pred: Iterable) -> pd.DataFrame:
    """Per-label precision, recall, F1 and support, plus an 'overall' accuracy row."""
    df = pd.DataFrame({"t": list(y_true), "p": list(y_pred)})
    rows = []
    for label in sorted(set(df["t"]) | set(df["p"].dropna())):
        tp = int(((df.t == label) & (df.p == label)).sum())
        fp = int(((df.t != label) & (df.p == label)).sum())
        fn = int(((df.t == label) & (df.p != label)).sum())
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        rows.append({"label": label, "precision": prec, "recall": rec, "f1": f1, "support": int((df.t == label).sum())})
    acc = float((df.t == df.p).mean()) if len(df) else 0.0
    rows.append({"label": "overall_accuracy", "precision": acc, "recall": acc, "f1": acc, "support": len(df)})
    return pd.DataFrame(rows)


def straight_through_rate(routes: Iterable[str]) -> float:
    """Share of requests that need no human touch (fast-track or no auth required)."""
    r = list(routes)
    return sum(x in ("FAST_TRACK", "NOT_REQUIRED") for x in r) / len(r) if r else 0.0
