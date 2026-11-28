from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import mean
from typing import Iterable

from ..config import settings
from ..models import SymptomLog, utcnow

BANDS = [("Mild (1-3)", 1, 3), ("Moderate (4-6)", 4, 6), ("High (7-10)", 7, 10)]


def key(description: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", description.lower())).strip()


def severity_trend(rows: Iterable[SymptomLog]) -> list[dict]:
    return [{"id": r.id, "created_at": r.created_at.isoformat() + "Z", "severity": r.severity, "description": r.description}
            for r in sorted(rows, key=lambda r: r.created_at)]


def frequency(rows: Iterable[SymptomLog], top: int = 10) -> list[dict]:
    groups: dict[str, list[SymptomLog]] = defaultdict(list)
    for r in rows:
        groups[key(r.description)].append(r)
    out = []
    for k, items in groups.items():
        label = Counter(i.description for i in items).most_common(1)[0][0]
        out.append({"symptom": label, "count": len(items), "average_severity": round(mean(i.severity for i in items), 1),
                    "last_seen": max(i.created_at for i in items).isoformat() + "Z"})
    out.sort(key=lambda d: (-d["count"], d["symptom"].lower()))
    return out[:top]


def distribution(rows: Iterable[SymptomLog]) -> dict:
    rows = list(rows)
    c = Counter(r.severity for r in rows)
    return {
        "by_score": [{"severity": s, "count": c.get(s, 0)} for s in range(1, 11)],
        "bands": [{"band": name, "count": sum(c.get(s, 0) for s in range(lo, hi + 1))} for name, lo, hi in BANDS],
        "total": len(rows),
    }


def _change(sevs: list[int]) -> str:
    if len(sevs) < 2:
        return "insufficient data"
    half = len(sevs) // 2
    first, last = mean(sevs[:half]), mean(sevs[len(sevs) - half:])
    if last - first >= 1.5:
        return "increasing"
    if first - last >= 1.5:
        return "decreasing"
    return "stable"


def patterns(rows: Iterable[SymptomLog]) -> list[dict]:
    """Symptoms the patient has logged at least twice, with how severity moved between first and last entries."""
    groups: dict[str, list[SymptomLog]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: r.created_at):
        groups[key(r.description)].append(r)
    out = []
    for items in groups.values():
        if len(items) < 2:
            continue
        sevs = [i.severity for i in items]
        label = Counter(i.description for i in items).most_common(1)[0][0]
        out.append({"symptom": label, "count": len(items), "first_seen": items[0].created_at.isoformat() + "Z",
                    "last_seen": items[-1].created_at.isoformat() + "Z", "average_severity": round(mean(sevs), 1),
                    "first_severity": sevs[0], "latest_severity": sevs[-1], "severity_change": _change(sevs)})
    out.sort(key=lambda d: (-d["count"], d["symptom"].lower()))
    return out


def insights(rows: list[SymptomLog]) -> list[dict]:
    """Plain-language pattern notes derived from the data. Educational; not clinical conclusions."""
    out: list[dict] = []
    if not rows:
        return out
    pats = patterns(rows)
    for p in pats[:3]:
        out.append({"type": "repeated_symptom", "text": f"'{p['symptom']}' has been logged {p['count']} times (average severity {p['average_severity']}/10)."})
        if p["severity_change"] in ("increasing", "decreasing"):
            out.append({"type": "severity_change", "text": f"Severity for '{p['symptom']}' appears to be {p['severity_change']} (from {p['first_severity']} to {p['latest_severity']})."})
    cutoff = utcnow() - timedelta(days=7)
    recent = [r for r in rows if r.created_at >= cutoff]
    high_recent = [r for r in recent if r.severity >= settings.high_severity_threshold]
    if high_recent:
        out.append({"type": "high_severity", "text": f"{len(high_recent)} entr{'y' if len(high_recent) == 1 else 'ies'} in the last 7 days had severity {settings.high_severity_threshold} or above and may be worth clinical review."})
    ordered = sorted(rows, key=lambda r: r.created_at)
    if len(ordered) >= 6:
        a, b = mean(r.severity for r in ordered[-3:]), mean(r.severity for r in ordered[-6:-3])
        if abs(a - b) >= 1:
            out.append({"type": "overall_change", "text": f"Average severity of the latest 3 entries ({a:.1f}) is {'higher' if a > b else 'lower'} than the 3 before them ({b:.1f})."})
    if not out:
        out.append({"type": "info", "text": "No repeated symptoms or notable severity changes yet. More entries make patterns easier to see."})
    return out


def summary(rows: list[SymptomLog], flag_count: int = 0) -> dict:
    ordered = sorted(rows, key=lambda r: r.created_at, reverse=True)
    week = [r for r in rows if r.created_at >= utcnow() - timedelta(days=7)]
    return {
        "total_entries": len(rows),
        "latest_entry_at": ordered[0].created_at.isoformat() + "Z" if ordered else None,
        "latest_severity": ordered[0].severity if ordered else None,
        "latest_description": ordered[0].description if ordered else None,
        "entries_last_7_days": len(week),
        "average_severity_last_7_days": round(mean(r.severity for r in week), 1) if week else None,
        "average_severity_all": round(mean(r.severity for r in rows), 1) if rows else None,
        "high_severity_entries": sum(1 for r in rows if r.severity >= settings.high_severity_threshold),
        "red_flag_entries": flag_count,
        "high_severity_threshold": settings.high_severity_threshold,
    }
