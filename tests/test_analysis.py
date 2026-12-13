import json

from app import nodes, skills as skills_mod
from app.analysis import ungrounded_numbers
from app.graph import build_graph
from app.llm import StructuredOutputError
from app.normalization import normalize_posting
from app.salary import percentile, salary_analysis
from app.schemas import BriefDraft, InsightDraft, MarketBrief, PostingSkills, SkillExtraction
from tests.test_pipeline import FakeLLM, FakeTool, fake_structured, raw_posting

CFG = {"configurable": {"thread_id": "e2e"}}


def _n(i, **kw):
    return normalize_posting(raw_posting(i, **kw))


# ---------------------------------------------------------------- salary
def test_median_and_middle_50_percent():
    assert percentile([5, 1, 3, 2, 4], 0.5) == 3
    assert percentile([5, 1, 3, 2, 4], 0.25) == 2
    assert percentile([5, 1, 3, 2, 4], 0.75) == 4
    assert percentile([10, 20, 30, 40], 0.25) == 17.5
    assert percentile([], 0.5) is None


def test_salary_normalisation_and_exclusions():
    posts = [_n(1, salary=(1_000_000.0, 1_400_000.0)),          # annual
             _n(2, salary=(50_000.0, 70_000.0)),                # monthly -> x12
             _n(3, salary=(500.0, 700.0)),                      # hourly -> x2080
             _n(4, salary=(5.0, 8.0)),                          # implausible in every reading
             _n(5, salary=(100.0, 200.0), predicted=True),      # Adzuna estimate
             _n(6)]                                             # no salary
    s = salary_analysis(posts, "INR")
    assert s["usable_count"] == 3 and s["disclosed_count"] == 4
    assert s["converted"] == {"annual": 1, "monthly": 1, "hourly": 1}
    assert s["excluded"] == {"predicted": 1, "missing": 1, "implausible": 1, "other_currency": 0}
    assert s["lowest"] == 600_000 and s["highest"] == 1_456_000 and s["median"] == 1_200_000
    assert s["band_available"] is False            # fewer than 5 usable salaries: no band


# ---------------------------------------------------------------- skills
def test_scan_merges_aliases():
    text = "Postgres, PostgreSQL and postgresql; JS or JavaScript; Node and Node.js; AWS / Amazon Web Services"
    assert skills_mod.scan_skills(text) == {"postgresql", "javascript", "node.js", "aws"}


def test_extract_skills_merges_variants_and_counts_once(monkeypatch):
    def fake(schema, messages):
        ids = [x["id"] for x in json.loads(messages[-1].content)]
        return SkillExtraction(postings=[PostingSkills(id=i, skills=["Postgres", "PostgreSQL", "postgres", "Advanced Excel"])
                                         for i in ids])
    monkeypatch.setattr(skills_mod, "structured_call", fake)
    per, stats = skills_mod.extract_skills([{"title": "Analyst", "description": "Python python PYTHON"}])
    assert per[0] == {"python", "postgresql", "excel"}
    sk = skills_mod.skills_analysis(1, per, stats)
    assert {x["canonical"]: x["postings"] for x in sk["top"]}["python"] == 1


def test_more_than_200_postings_are_batched_not_truncated(monkeypatch):
    calls = []

    def fake(schema, messages):
        ids = [x["id"] for x in json.loads(messages[-1].content)]
        calls.append(len(ids))
        return SkillExtraction(postings=[PostingSkills(id=i, skills=["Python"]) for i in ids])
    monkeypatch.setattr(skills_mod, "structured_call", fake)
    posts = [{"title": f"Dev {i}", "description": "x"} for i in range(450)]
    per, stats = skills_mod.extract_skills(posts)
    assert calls == [100, 100, 100, 100, 50]
    assert len(per) == 450 and stats["fallback_postings"] == 0
    sk = skills_mod.skills_analysis(450, per, stats)
    assert sk["top"][0]["canonical"] == "python" and sk["top"][0]["postings"] == 450   # each posting counted once


def test_invalid_llm_output_falls_back_to_vocabulary(monkeypatch):
    def boom(schema, messages):
        raise StructuredOutputError("bad json")
    monkeypatch.setattr(skills_mod, "structured_call", boom)
    per, stats = skills_mod.extract_skills([{"title": "BI", "description": "Needs SQL and Power BI"}])
    assert per[0] == {"sql", "power bi"} and stats["fallback_postings"] == 1 and stats["llm_batches_ok"] == 0


# ---------------------------------------------------------------- grounding
def test_numbers_must_come_from_the_facts():
    allowed = {41.0, 100.0}
    assert ungrounded_numbers("41 postings out of 100", allowed) == []
    assert ungrounded_numbers("about 57 postings", allowed) == [57.0]
    assert ungrounded_numbers("the top 5 employers", allowed) == []      # small counts are not policed


# ---------------------------------------------------------------- end to end
def _postings(n=20):
    return [raw_posting(i, desc=f"Python and SQL required, role {i}",
                        salary=(1_000_000.0, 1_400_000.0) if i < 8 else (None, None)) for i in range(n)]


GOOD_DRAFT = BriefDraft(
    summary="Demand looks steady across many employers.",
    insights=[InsightDraft(fact_id="demand_volume", finding="20 unique relevant postings were found.",
                           explanation="Enough volume to analyse with caveats.")],
    recommended_title="Data Analyst", search_recommendations=["Lead the ad with Python and SQL."],
    outlook_reason="Many employers are hiring for this profile.")


def _run(monkeypatch, draft, make=lambda a: _postings()):
    def fake(schema, messages):
        if schema is BriefDraft:
            if isinstance(draft, Exception):
                raise draft
            return draft
        return fake_structured(schema, messages)
    monkeypatch.setattr(nodes, "structured_call", fake)
    monkeypatch.setattr(nodes, "get_llm", lambda *a, **k: FakeLLM())
    monkeypatch.setattr(nodes, "search_jobs", FakeTool(make))
    return build_graph().invoke({"original_request": "Data Analyst jobs in Bangalore"}, CFG)


def test_valid_json_and_markdown_describe_the_same_brief(monkeypatch):
    out = _run(monkeypatch, GOOD_DRAFT)
    brief = MarketBrief.model_validate(json.loads(out["report_json"]))
    assert brief.run_notes.unique_postings_analyzed == 20
    assert brief.hiring_outlook.rating == "Competitive"
    assert "Python" in brief.recommendations.top_skills
    assert "1,200,000" in brief.recommendations.salary_band
    assert brief.insights[0].evidence_count == 20 and brief.insights[0].finding.startswith("20 unique")
    md = out["report_md"]
    assert all(i.finding in md for i in brief.insights) and "Competitive" in md


def test_ungrounded_numbers_are_replaced(monkeypatch):
    bad = GOOD_DRAFT.model_copy(update={"summary": "There are 9999 open roles.",
                                        "outlook_reason": "About 7777 candidates compete."})
    out = _run(monkeypatch, bad)
    assert "9999" not in out["report_md"] and "7777" not in out["report_md"]
    brief = MarketBrief.model_validate(json.loads(out["report_json"]))
    warnings = brief.run_notes.warnings_and_errors
    assert any("summary" in w and "not found in the computed facts" in w for w in warnings)
    assert any("outlook reason" in w for w in warnings)


def test_brief_is_generated_when_the_llm_fails(monkeypatch):
    out = _run(monkeypatch, StructuredOutputError("down"))
    brief = MarketBrief.model_validate(json.loads(out["report_json"]))
    assert len(brief.insights) >= 4 and any("Brief narrative" in e for e in out["errors"])


def test_empty_market_still_produces_a_valid_brief(monkeypatch):
    out = _run(monkeypatch, GOOD_DRAFT, make=lambda a: [])
    brief = MarketBrief.model_validate(json.loads(out["report_json"]))
    assert brief.hiring_outlook.rating == "Hard to fill" and brief.insights[0].evidence_count == 0
    assert "No relevant postings" in out["report_md"]