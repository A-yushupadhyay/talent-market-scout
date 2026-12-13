from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app import config
from app.nodes import (abort_request, analyze_market, broaden_search, clarify_request, fetch_postings,
                       generate_report, intake_assess, normalize_dedupe, plan_search, validate_report)
from app.state import AgentState


def route_after_assess(state: AgentState) -> str:
    """Decision A: clarify or skip."""
    if state.get("fatal_error"):
        return "abort_request"
    if state.get("is_clear"):
        return "plan_search"
    if state.get("clarification_rounds", 0) < config.MAX_CLARIFY_ROUNDS:
        return "clarify_request"
    if state.get("role") and state.get("location") and state.get("country"):
        return "plan_search"          # proceed with documented assumptions
    return "abort_request"


def route_after_dedupe(state: AgentState) -> str:
    """Decision B: enough postings, or broaden (max 2 retries)."""
    if state.get("fatal_error"):
        return "abort_request"
    if not state.get("last_attempt_api_ok", False):
        return "analyze_market"       # broadening cannot fix an API outage; disclose instead
    enough = len(state.get("unique_postings", [])) >= config.MIN_POSTINGS
    if enough or state.get("retries_used", 0) >= config.MAX_RETRIES:
        return "analyze_market"
    return "broaden_search"


def build_graph(checkpointer=None):
    g = StateGraph(AgentState)
    g.add_node("intake_assess", intake_assess)
    g.add_node("clarify_request", clarify_request)
    g.add_node("plan_search", plan_search)
    g.add_node("fetch_postings", fetch_postings)
    g.add_node("normalize_dedupe", normalize_dedupe)
    g.add_node("broaden_search", broaden_search)
    g.add_node("analyze_market", analyze_market)
    g.add_node("generate_report", generate_report)
    g.add_node("validate_report", validate_report)
    g.add_node("abort_request", abort_request)

    g.add_edge(START, "intake_assess")
    g.add_conditional_edges("intake_assess", route_after_assess,
                            ["clarify_request", "plan_search", "abort_request"])
    g.add_edge("clarify_request", "intake_assess")
    g.add_edge("plan_search", "fetch_postings")
    g.add_edge("fetch_postings", "normalize_dedupe")
    g.add_conditional_edges("normalize_dedupe", route_after_dedupe,
                            ["analyze_market", "broaden_search", "abort_request"])
    g.add_edge("broaden_search", "fetch_postings")
    g.add_edge("analyze_market", "generate_report")
    g.add_edge("generate_report", "validate_report")
    g.add_edge("validate_report", END)
    g.add_edge("abort_request", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())