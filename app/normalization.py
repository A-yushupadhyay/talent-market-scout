"""Pure functions: clean one raw posting into a consistent shape. No I/O, no LLM."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

_WS = re.compile(r"\s+")
_COMPANY_SUFFIXES = {"pvt", "private", "ltd", "limited", "llc", "llp", "inc", "incorporated",
                     "corp", "corporation", "co", "plc", "gmbh"}


def _clean(text: Optional[str]) -> str:
    return _WS.sub(" ", (text or "").strip().lower())


def normalize_title(title: Optional[str]) -> str:
    t = re.sub(r"[\(\[].*?[\)\]]", " ", _clean(title))      # drop "(Remote)" style tags
    t = re.sub(r"[^a-z0-9+#. ]", " ", t)                    # keep c++, c#, .net
    return _WS.sub(" ", t).strip(" .")


def normalize_company(name: Optional[str]) -> str:
    t = re.sub(r"[^a-z0-9 ]", " ", _clean(name))
    words = [w for w in t.split() if w not in _COMPANY_SUFFIXES]
    return " ".join(words) or "unknown"


def normalize_location(loc: Optional[str]) -> str:
    parts = [p.strip() for p in _clean(loc).split(",") if p.strip()]
    return ", ".join(parts[:2]) or "unknown"


def parse_date(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def canonical_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    parts = urlsplit(url.strip())
    if not parts.netloc:
        return None
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def description_fingerprint(desc: Optional[str]) -> str:
    """Hash of the whole (truncated) snippet. Empty description -> empty fingerprint -> never used to merge."""
    text = re.sub(r"[^a-z0-9]", "", _clean(desc))
    return hashlib.sha1(text.encode()).hexdigest()[:12] if text else ""


def _positive_number(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f > 0 else None


def normalize_posting(raw: dict, now: Optional[datetime] = None) -> dict:
    """Return a copy of the raw posting plus normalized fields. Original fields are kept for traceability."""
    now = now or datetime.now(timezone.utc)
    smin, smax = _positive_number(raw.get("salary_min")), _positive_number(raw.get("salary_max"))
    if smin and smax and smin > smax:
        smin, smax = smax, smin
    posted = parse_date(raw.get("created"))
    p = dict(raw)
    p.update(
        norm_title=normalize_title(raw.get("title")),
        norm_company=normalize_company(raw.get("company")),
        norm_location=normalize_location(raw.get("location")),
        posted_at=posted.isoformat() if posted else None,
        age_days=max((now - posted).days, 0) if posted else None,
        canonical_url=canonical_url(raw.get("url")),
        desc_fp=description_fingerprint(raw.get("description")),
        salary_min=smin,
        salary_max=smax,
        # predicted salaries are estimates, not disclosed pay
        salary_disclosed=bool(not raw.get("salary_is_predicted") and (smin or smax)),
    )
    return p


def is_relevant_title(norm_title: str, keywords: list[str]) -> bool:
    for kw in keywords:
        k = normalize_title(kw)
        if k and re.search(rf"(?<![a-z0-9]){re.escape(k)}s?(?![a-z0-9])", norm_title):
            return True
    return False