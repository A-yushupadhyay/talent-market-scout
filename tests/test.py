from langgraph.types import Command

from app import nodes
from app.graph import build_graph
from app.schemas import ParsedRequest

CFG = {"configurable": {"thread_id": "t1"}}


def _fake_llm(monkeypatch, responses):
    calls = []

    def fake(schema, messages):
        calls.append(messages)
        return responses[len(calls) - 1]

    monkeypatch.setattr(nodes, "structured_call", fake)
    return calls


def test_clear_request_skips_pause(monkeypatch):
    calls = _fake_llm(monkeypatch, [ParsedRequest(role="Data Analyst", location="Bangalore", country="in", is_clear=True)])
    out = build_graph().invoke({"original_request": "Data Analyst jobs in Bangalore"}, CFG)
    assert "__interrupt__" not in out
    assert out["role"] == "Data Analyst" and len(calls) == 1


def test_ambiguous_request_pauses_then_resumes_same_thread(monkeypatch):
    calls = _fake_llm(monkeypatch, [
        ParsedRequest(role=None, location="Texas", country="us", is_clear=False,
                      clarification_questions=["Which kind of engineer?", "Whole state or one city?"]),
        ParsedRequest(role="Software Engineer", location="Texas", country="us", is_clear=True),
    ])
    graph = build_graph()
    out = graph.invoke({"original_request": "Engineer jobs in Texas"}, CFG)

    assert out["__interrupt__"][0].value["questions"][0] == "Which kind of engineer?"
    assert graph.get_state(CFG).next == ("clarify_request",)      # checkpointed, waiting

    out = graph.invoke(Command(resume=["Software", "Whole state"]), CFG)
    assert "__interrupt__" not in out
    assert out["role"] == "Software Engineer"
    assert out["qa_history"][0]["answer"] == "Software"
    assert len(calls) == 2            # intake ran again with the answers; nothing restarted from scratch