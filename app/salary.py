"""Salary normalisation and statistics. Pure functions, no I/O.

Adzuna documents salaries as annual figures but sends no period field, so we assume annual and only reinterpret a
value as monthly or hourly when the annual reading is implausible for the currency AND the reinterpretation lands
inside the plausible range. A range is kept only if BOTH ends are plausible after conversion and the high end is
at most MAX_RANGE_RATIO times the low end (mixed-scale ranges such as monthly-min / annual-max are excluded).
Missing pay is never treated as zero.
"""
from __future__ import annotations

import math

from app import config

HOURS_PER_YEAR = 2080
MONTHS_PER_YEAR = 12
MAX_RANGE_RATIO = 5
PLAUSIBLE_ANNUAL = {            # (low, high) plausible annual pay per currency
    "INR": (120_000, 100_000_000), "USD": (15_000, 1_000_000), "GBP": (10_000, 700_000),
    "EUR": (10_000, 800_000), "CAD": (15_000, 1_000_000), "AUD": (15_000, 1_000_000),
    "SGD": (12_000, 1_000_000),
}
_PERIOD_BASIS = {"year": "annual", "annual": "annual", "month": "monthly", "monthly": "monthly",
                 "hour": "hourly", "hourly": "hourly"}
_FACTOR = {"annual": 1, "monthly": MONTHS_PER_YEAR, "hourly": HOURS_PER_YEAR}


def percentile(values: list[float], q: float) -> float | None:
    """Linear-interpolation percentile (the common 'type 7' method). q in [0, 1]."""
    if not values:
        return None
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def salary_basis(value: float, currency: str, period: str | None = None) -> str:
    """Return 'annual', 'monthly', 'hourly' or 'excluded' for a raw salary figure."""
    if period and period.lower() in _PERIOD_BASIS:
        return _PERIOD_BASIS[period.lower()]
    band = PLAUSIBLE_ANNUAL.get(currency)
    if band is None:
        return "annual"
    lo, hi = band
    if lo <= value <= hi:
        return "annual"
    for basis in ("monthly", "hourly"):
        if lo <= value * _FACTOR[basis] <= hi:
            return basis
    return "excluded"


def _plausible_range(lo: float, hi: float, currency: str) -> bool:
    band = PLAUSIBLE_ANNUAL.get(currency)
    if band and not (band[0] <= lo and hi <= band[1]):
        return False
    return hi <= lo * MAX_RANGE_RATIO


def salary_analysis(postings: list[dict], currency: str) -> dict:
    total = len(postings)
    excluded = {"predicted": 0, "missing": 0, "implausible": 0, "other_currency": 0}
    converted = {"annual": 0, "monthly": 0, "hourly": 0}
    rows: list[tuple[float, float]] = []
    disclosed = 0
    for p in postings:
        has_values = bool(p.get("salary_min") or p.get("salary_max"))
        if p.get("salary_is_predicted") and has_values:
            excluded["predicted"] += 1          # Adzuna estimate, not disclosed pay
            continue
        if not p.get("salary_disclosed"):
            excluded["missing"] += 1
            continue
        if p.get("currency") not in (None, currency):
            excluded["other_currency"] += 1
            continue
        disclosed += 1
        low_raw = p.get("salary_min") or p.get("salary_max")
        high_raw = p.get("salary_max") or p.get("salary_min")
        basis = salary_basis(high_raw, currency, p.get("salary_period"))
        if basis == "excluded":
            excluded["implausible"] += 1
            continue
        factor = _FACTOR[basis]
        lo, hi = low_raw * factor, high_raw * factor
        if not _plausible_range(lo, hi, currency):
            excluded["implausible"] += 1
            continue
        rows.append((lo, hi))
        converted[basis] += 1

    mids = [(lo + hi) / 2 for lo, hi in rows]
    result = {
        "currency": currency, "period": "annual", "total_postings": total,
        "disclosed_count": disclosed, "usable_count": len(rows),
        "disclosure_pct": round(100 * disclosed / total) if total else 0,
        "excluded": excluded, "converted": converted,
        "band_available": len(rows) >= config.MIN_SALARY_POSTINGS,
    }
    if rows:
        result.update(lowest=min(lo for lo, _ in rows), highest=max(hi for _, hi in rows),
                      median=percentile(mids, 0.5), p25=percentile(mids, 0.25), p75=percentile(mids, 0.75))
    return result