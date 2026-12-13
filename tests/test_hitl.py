from langgraph.types import Command

from app import nodes
from app.graph import build_graph
from app.schemas import ParsedRequest, SearchPlan
from tests.test_pipeline import FakeLLM, FakeTool, raw_posting

CFG = {"configurable": {"thread_id": "t1"}}


def _fakes(monkeypatch, intake_responses, role):
    """Fake the intake answers (in order), the planner, the tool-calling model and the jobs API."""
    intake_calls = []

    def fake_structured(schema, messages):
        if schema is ParsedRequest:
            intake_calls.append(messages)
            return intake_responses[len(intake_calls) - 1]
        return SearchPlan(title_variants=[role], relevance_keywords=[role.lower()])

    monkeypatch.setattr(nodes, "structured_call", fake_structured)
    monkeypatch.setattr(nodes, "get_llm", lambda *a, **k: FakeLLM())
    monkeypatch.setattr(nodes, "search_jobs",
                        FakeTool(lambda a: [raw_posting(i, title=role) for i in range(20)]))
    return intake_calls


def test_clear_request_skips_pause(monkeypatch):
    calls = _fakes(monkeypatch,
                   [ParsedRequest(role="Data Analyst", location="Bangalore", country="in", is_clear=True)],
                   role="Data Analyst")
    out = build_graph().invoke({"original_request": "Data Analyst jobs in Bangalore"}, CFG)
    assert "__interrupt__" not in out
    assert out["role"] == "Data Analyst" and len(calls) == 1
    assert len(out["unique_postings"]) == 20          # ran all the way through fetch + dedupe


def test_ambiguous_request_pauses_then_resumes_same_thread(monkeypatch):
    calls = _fakes(monkeypatch, [
        ParsedRequest(role=None, location="Texas", country="us", is_clear=False,
                      clarification_questions=["Which kind of engineer?", "Whole state or one city?"]),
        ParsedRequest(role="Software Engineer", location="Texas", country="us", is_clear=True),
    ], role="Software Engineer")
    graph = build_graph()
    out = graph.invoke({"original_request": "Engineer jobs in Texas"}, CFG)

    assert out["__interrupt__"][0].value["questions"][0] == "Which kind of engineer?"
    assert graph.get_state(CFG).next == ("clarify_request",)      # checkpointed, waiting
    assert not out.get("raw_postings")                            # nothing was fetched before the pause
    assert not out.get("search_attempts")                         # and no API call was even attempted                            # nothing was fetched before the pause

    out = graph.invoke(Command(resume=["Software", "Whole state"]), CFG)
    assert "__interrupt__" not in out
    assert out["role"] == "Software Engineer"
    assert out["qa_history"][0]["answer"] == "Software"
    assert len(calls) == 2                       # intake re-ran with the answers; nothing restarted from scratch
    assert len(out["unique_postings"]) == 20     # and the run continued through fetch after resuming