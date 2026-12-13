"""Adzuna jobs API exposed as a LangChain tool.

Design notes:
- One call = one page. The model chooses role/location/page; the graph node
  decides how many pages to request (keeps API usage bounded).
- Always returns a dict (never raises) so the graph can record the failure
  in state and carry on. Errors never contain the URL (it holds the API key).
- Salary currency is derived from the country code, Adzuna does not send it.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

import requests
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from app import config
from app.mock_jobs import mock_search

log = logging.getLogger(__name__)

ADZUNA_BASE = "https://api.adzuna.com/v1/api/jobs"
CURRENCY_BY_COUNTRY = {
    "in": "INR", "us": "USD", "gb": "GBP", "ca": "CAD", "au": "AUD", "nz": "NZD",
    "sg": "SGD", "za": "ZAR", "de": "EUR", "fr": "EUR", "es": "EUR", "it": "EUR",
    "nl": "EUR", "at": "EUR", "be": "EUR", "pl": "PLN", "br": "BRL", "mx": "MXN",
    "ch": "CHF",
}
TIMEOUT = (5, 15)       # connect, read (seconds)
MAX_ATTEMPTS = 3
_sleep = time.sleep     # patched in tests
_cache: dict[tuple, dict] = {}


class JobsAPIError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def _get_page(country: str, page: int, params: dict) -> dict:
    url = f"{ADZUNA_BASE}/{country}/search/{page}"
    last: JobsAPIError | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = requests.get(url, params=params, timeout=TIMEOUT)
        except requests.Timeout:
            last = JobsAPIError("timeout", "Adzuna request timed out")
        except requests.ConnectionError:
            last = JobsAPIError("connection", "Could not connect to Adzuna")
        else:
            code = resp.status_code
            if code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    raise JobsAPIError("invalid_response", "Adzuna returned non-JSON body")
                if not isinstance(data, dict) or "results" not in data:
                    raise JobsAPIError("invalid_response", "Adzuna response missing 'results'")
                return data
            if code in (401, 403):
                raise JobsAPIError("auth", f"Adzuna rejected credentials (HTTP {code})")
            if code == 429:
                last = JobsAPIError("rate_limit", "Adzuna rate limit hit (HTTP 429)")
            elif code >= 500:
                last = JobsAPIError("server_error", f"Adzuna server error (HTTP {code})")
            else:
                raise JobsAPIError("http_error", f"Adzuna returned HTTP {code}")
        if attempt < MAX_ATTEMPTS:
            wait = 2 ** attempt
            log.warning("Adzuna %s, retry %d/%d in %ss", last.kind, attempt, MAX_ATTEMPTS - 1, wait)
            _sleep(wait)
    raise last  # type: ignore[misc]


def _to_posting(r: dict, currency: str) -> dict:
    """Map one Adzuna result to our flat shape. Missing fields become None, never guessed."""
    loc = r.get("location") or {}
    return {
        "source": "adzuna",
        "source_job_id": str(r["id"]) if r.get("id") is not None else None,
        "title": r.get("title"),
        "company": (r.get("company") or {}).get("display_name"),
        "location": loc.get("display_name"),
        "location_area": loc.get("area") or [],
        "salary_min": r.get("salary_min"),
        "salary_max": r.get("salary_max"),
        "salary_is_predicted": str(r.get("salary_is_predicted", "0")) == "1",
        "currency": currency,
        "created": r.get("created"),
        "url": r.get("redirect_url"),
        "description": r.get("description") or "",
        "contract_time": r.get("contract_time"),
        "contract_type": r.get("contract_type"),
        "category": (r.get("category") or {}).get("label"),
    }


class SearchJobsInput(BaseModel):
    role: str = Field(description="Job title keywords, short, e.g. 'Python Backend Engineer'. Words are matched together, so long titles return fewer results.")
    location: str = Field(description="City, state or region, e.g. 'Bangalore' or 'Austin, Texas'")
    country: str = Field(description="Adzuna country code, e.g. 'in' for India, 'us' for United States, 'gb' for UK")
    page: int = Field(default=1, ge=1, le=10, description="Result page, starting at 1")
    results_per_page: int = Field(default=50, ge=1, le=50, description="Results per page, max 50")
    max_days_old: Optional[int] = Field(default=30, ge=1, le=365, description="Only postings newer than this many days")
    salary_min: Optional[int] = Field(default=None, ge=0, description="Minimum annual salary filter, only if the user asked for one")


def _result(ok: bool, **kw) -> dict:
    base = {"ok": ok, "source": "adzuna", "is_mock": False, "cached": False, "country": None,
            "currency": None, "page": None, "total_available": 0, "returned": 0,
            "postings": [], "error": None, "error_kind": None}
    base.update(kw)
    return base


@tool(args_schema=SearchJobsInput)
def search_jobs(role: str, location: str, country: str, page: int = 1,
                results_per_page: int = 50, max_days_old: Optional[int] = 30,
                salary_min: Optional[int] = None) -> dict:
    """Search real job postings on Adzuna for a role in a location. Returns one page of
    postings plus the total number of matches available. Call again with page+1 for more."""
    country = country.lower().strip()
    currency = CURRENCY_BY_COUNTRY.get(country)
    if currency is None:
        return _result(False, country=country, page=page, error_kind="bad_country",
                       error=f"Unsupported Adzuna country code '{country}'")

    key = (role.lower().strip(), location.lower().strip(), country, page,
           results_per_page, max_days_old, salary_min)
    if key in _cache:
        return {**_cache[key], "cached": True}

    # Explicit mock mode only. Missing credentials never silently falls back to fake data.
    if config.USE_MOCK_JOBS:
        postings, total = mock_search(role, location, page, results_per_page, config.MOCK_TOTAL)
        for p in postings:
            p["currency"] = currency
        res = _result(True, source="MOCK", is_mock=True, country=country, currency=currency,
                      page=page, total_available=total, returned=len(postings), postings=postings)
        _cache[key] = res
        return res

    if not (config.ADZUNA_APP_ID and config.ADZUNA_APP_KEY):
        return _result(False, country=country, page=page, error_kind="auth",
                       error="ADZUNA_APP_ID / ADZUNA_APP_KEY not set (set USE_MOCK_JOBS=true for labelled test data)")

    params = {"app_id": config.ADZUNA_APP_ID, "app_key": config.ADZUNA_APP_KEY,
              "what": role, "where": location, "results_per_page": results_per_page,
              "content-type": "application/json"}
    if max_days_old:
        params["max_days_old"] = max_days_old
    if salary_min:
        params["salary_min"] = salary_min

    try:
        data = _get_page(country, page, params)
    except JobsAPIError as e:
        log.error("search_jobs failed (%s): %s", e.kind, e)
        return _result(False, country=country, currency=currency, page=page,
                       error=str(e), error_kind=e.kind)

    postings = [_to_posting(r, currency) for r in data.get("results", []) if isinstance(r, dict)]
    res = _result(True, country=country, currency=currency, page=page,
                  total_available=int(data.get("count") or 0), returned=len(postings), postings=postings)
    _cache[key] = res
    return res