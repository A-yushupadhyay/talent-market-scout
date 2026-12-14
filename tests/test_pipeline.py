import json
from types import SimpleNamespace

import pytest

from app import config, nodes
from app.deduplication import deduplicate
from app.graph import build_graph
from app.normalization import is_relevant_title, normalize_posting
from app.schemas import ParsedRequest, SearchPlan
from app.llm import StructuredOutputError

CFG = {"configurable": {"thread_id": "t"}}


def raw_posting(i, title="Data Analyst", company=None, desc=None, salary=(None, None), predicted=False):
    return {"source": "adzuna", "source_job_id": str(i), "title": title, "company": company or f"Company {i}",
            "location": "Bangalore, Karnataka", "location_area": [], "salary_min": salary[0],
            "salary_max": salary[1], "salary_is_predicted": predicted, "currency": "INR",
            "created": "2026-12-01T00:00:00Z", "url": f"https://www.adzuna.in/details/{i}?utm=x",
            "description": desc if desc is not None else f"Unique description {i}",
            "contract_time": None, "contract_type": None, "category": None}


def _norm(*raws):
    return [normalize_posting(r) for r in raws]


# ---------------------------------------------------------------- unit: normalization / dedupe
def test_exact_duplicates_by_id_and_url():
    a = raw_posting(1)
    b = dict(a)                                         # same id
    c = {**a, "source_job_id": "99"}                    # different id, same canonical url
    unique, stats = deduplicate(_norm(a, b, c))
    assert len(unique) == 1 and stats["exact_duplicates"] == 2


def test_repost_with_new_id_and_url_is_merged():
    a = raw_posting(1, desc="Same text")
    b = {**raw_posting(2, desc="Same text"), "company": a["company"]}
    unique, stats = deduplicate(_norm(a, b))
    assert len(unique) == 1 and stats["repost_duplicates"] == 1 and unique[0]["merged_ids"] == ["2"]


def test_separate_vacancies_with_different_descriptions_are_kept():
    a = raw_posting(1, company="Acme", desc="Team A: pricing analytics")
    b = raw_posting(2, company="Acme", desc="Team B: fraud analytics")
    unique, _ = deduplicate(_norm(a, b))
    assert len(unique) == 2


def test_missing_fields_do_not_crash_or_merge():
    blank = {"title": None, "company": None, "location": None, "description": "", "url": None,
             "source_job_id": None, "created": "not-a-date", "salary_min": "abc", "salary_max": 0}
    unique, _ = deduplicate(_norm(blank, dict(blank)))
    assert len(unique) == 2
    n = normalize_posting(blank)
    assert n["posted_at"] is None and n["salary_min"] is None and n["salary_max"] is None
    assert n["norm_company"] == "unknown" and n["salary_disclosed"] is False


def test_salary_cleaning_and_predicted_flag():
    swapped = normalize_posting(raw_posting(1, salary=(300000.0, 100000.0)))
    assert (swapped["salary_min"], swapped["salary_max"]) == (100000.0, 300000.0) and swapped["salary_disclosed"]
    assert normalize_posting(raw_posting(2, salary=(100000.0, 200000.0), predicted=True))["salary_disclosed"] is False


def test_relevance_matching():
    assert is_relevant_title("senior data analyst", ["data analyst"])
    assert not is_relevant_title("civil engineer", ["software engineer"])
    assert not is_relevant_title("javascript developer", ["java"])


# ---------------------------------------------------------------- graph-level: fakes for LLM and tool
def fake_structured(schema, messages):
    if schema is ParsedRequest:
        return ParsedRequest(role="Data Analyst", location="Bangalore", country="in", is_clear=True)
    if schema is SearchPlan:
        return SearchPlan(title_variants=["Data Analyst", "Data Analytics Specialist"],
                          broader_title_variants=["Business Analyst"],
                          relevance_keywords=["data analyst", "data analytics"],
                          broader_relevance_keywords=["business analyst"])
    raise StructuredOutputError("no fake for " + schema.__name__)


class FakeLLM:
    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        queries = json.loads(messages[-1].content)["title_queries"]
        calls = [{"name": "search_jobs", "args": {"role": q}, "id": str(i), "type": "tool_call"}
                 for i, q in enumerate(queries)]
        return SimpleNamespace(tool_calls=calls)


class FakeTool:
    def __init__(self, make_postings, error_kind=None):
        self.make_postings, self.error_kind, self.calls = make_postings, error_kind, []

    def invoke(self, args):
        self.calls.append(args)
        if self.error_kind:
            return {"ok": False, "source": "adzuna", "is_mock": False, "cached": False, "returned": 0,
                    "total_available": 0, "postings": [], "error": f"simulated {self.error_kind}",
                    "error_kind": self.error_kind}
        posts = self.make_postings(args)
        return {"ok": True, "source": "adzuna", "is_mock": False, "cached": False, "returned": len(posts),
                "total_available": len(posts), "postings": posts, "error": None, "error_kind": None}


@pytest.fixture
def run_graph(monkeypatch):
    def _run(tool):
        monkeypatch.setattr(nodes, "structured_call", fake_structured)
        monkeypatch.setattr(nodes, "get_llm", lambda *a, **k: FakeLLM())
        monkeypatch.setattr(nodes, "search_jobs", tool)
        return build_graph().invoke({"original_request": "Data Analyst jobs in Bangalore"}, CFG)
    return _run


def test_sufficient_postings_no_broadening(run_graph):
    tool = FakeTool(lambda a: [raw_posting(i) for i in range(20)])
    out = run_graph(tool)
    assert out["retries_used"] == 0 and len(out["unique_postings"]) == 20
    assert not any("target minimum" in x or "was broadened" in x for x in out["limitations"])

def test_insufficient_postings_broadens_then_stops_at_retry_cap(run_graph):
    tool = FakeTool(lambda a: [raw_posting(i) for i in range(3)])
    out = run_graph(tool)
    assert out["retries_used"] == config.MAX_RETRIES == 2
    assert {a["attempt"] for a in out["search_attempts"]} == {1, 2, 3}
    assert [a["max_days_old"] for a in out["search_attempts"] if a["page"] == 1][-1] == 180
    assert len(out["unique_postings"]) == 3
    assert any("Only 3" in x for x in out["limitations"])
    assert any("broadened 2x" in x for x in out["limitations"])


def test_empty_api_response_is_handled(run_graph):
    out = run_graph(FakeTool(lambda a: []))
    assert out["unique_postings"] == [] and out["retries_used"] == 2
    assert any("No relevant postings" in x for x in out["limitations"])


def test_timeout_is_disclosed_and_does_not_broaden(run_graph):
    out = run_graph(FakeTool(lambda a: [], error_kind="timeout"))
    assert out["retries_used"] == 0 and out["last_attempt_api_ok"] is False
    assert any("jobs API failed" in x for x in out["limitations"]) and out["errors"]


def test_rate_limit_stops_remaining_calls(run_graph):
    tool = FakeTool(lambda a: [], error_kind="rate_limit")
    out = run_graph(tool)
    assert len(tool.calls) == 1                         # second planned title never called
    assert any("rate_limit" in e for e in out["errors"])


def test_auth_error_aborts_with_clear_message(run_graph):
    out = run_graph(FakeTool(lambda a: [], error_kind="auth"))
    assert out["fatal_error"]
    assert not out.get("limitations")



def test_every_planned_title_is_queried_before_page_two(run_graph):
    counter = iter(range(10_000))
    tool = FakeTool(lambda a: [raw_posting(next(counter)) for _ in range(50)])
    run_graph(tool)
    assert [c["role"] for c in tool.calls[:2]] == ["Data Analyst", "Data Analytics Specialist"]
    assert {c["page"] for c in tool.calls[:2]} == {1}
