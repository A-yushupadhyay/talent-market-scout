from operator import add
from typing import Annotated, Optional
from typing_extensions import TypedDict


class AgentState(TypedDict, total=False):
    # request
    original_request: str
    role: Optional[str]
    location: Optional[str]
    country: Optional[str]          # Adzuna country code, e.g. "in", "us"
    seniority: Optional[str]
    work_mode: Optional[str]
    # human-in-the-loop
    is_clear: bool
    clarification_questions: list[str]
    clarification_rounds: int
    qa_history: Annotated[list[dict], add]
    assumptions: list[str]
    # search
    search_plan: dict                                  # cleaned LLM plan (primary + broader titles/keywords)
    search_params: dict                                # what the CURRENT attempt uses (titles, keywords, days, level)
    search_attempts: Annotated[list[dict], add]        # one record per API call
    retries_used: int                                  # broadenings so far (max 2)
    last_attempt_api_ok: bool                          # did at least one call succeed in the last attempt
    data_source: Optional[str]                         # "adzuna" or "MOCK"
    # data
    raw_postings: Annotated[list[dict], add]           # accumulates across attempts
    unique_postings: list[dict]                        # normalized, deduped, relevant (overwritten each pass)
    dedupe_stats: dict
    limitations: Annotated[list[str], add]
    # diagnostics
    fatal_error: Optional[str]
    errors: Annotated[list[str], add]
    run_notes: Annotated[list[str], add]
    analysis: dict
    brief: dict
    report_md: str
    report_json: str