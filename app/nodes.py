import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt

from app import config
from app.deduplication import deduplicate
from app.llm import StructuredOutputError, get_llm, structured_call
from app.normalization import is_relevant_title, normalize_posting
from app.prompts.fetch import FETCH_SYSTEM
from app.prompts.intake import INTAKE_SYSTEM
from app.prompts.planner import PLANNER_SYSTEM
from app.schemas import ParsedRequest, SearchPlan
from app.state import AgentState
from app.tools import CURRENCY_BY_COUNTRY, search_jobs


from pydantic import ValidationError

from app.analysis import build_analysis
from app.prompts.brief import BRIEF_SYSTEM
from app.report import assemble_brief, check_brief, render_markdown
from app.schemas import BriefDraft, MarketBrief
from app.skills import extract_skills

log = logging.getLogger(__name__)

GENERIC_SINGLE_WORDS = {"engineer", "developer", "manager", "analyst", "specialist", "consultant",
                        "executive", "associate", "lead", "senior", "junior", "intern", "officer"}
STOP_KINDS = {"auth", "bad_country"}    # errors where retrying or broadening cannot help


# ---------------------------------------------------------------- intake / clarify
def _format_request(state: AgentState) -> str:
    lines = [f"Original request: {state['original_request']}"]
    for qa in state.get("qa_history", []):
        lines.append(f"Q: {qa['question']}\nA: {qa['answer'] or '(no answer)'}")
    return "\n".join(lines)


def _fallback_questions(role, location, country) -> list[str]:
    qs = []
    if not role:
        qs.append("Which job title or role should I research?")
    if not location:
        qs.append("Which city, state or country should I search in?")
    elif not country:
        qs.append(f"Which country is '{location}' in?")
    return qs


def intake_assess(state: AgentState) -> dict:
    """Parse the request (plus any answers so far) and decide clear / not clear."""
    try:
        parsed = structured_call(ParsedRequest, [SystemMessage(INTAKE_SYSTEM), HumanMessage(_format_request(state))])
    except StructuredOutputError as e:
        log.error("intake failed: %s", e)
        return {"fatal_error": f"Could not interpret the request: {e}", "errors": [str(e)]}

    role = (parsed.role or "").strip() or None
    location = (parsed.location or "").strip() or None
    country = (parsed.country or "").lower().strip() or None
    if country not in CURRENCY_BY_COUNTRY:
        country = None

    questions = [q.strip() for q in parsed.clarification_questions if q.strip()][:3]
    is_clear = parsed.is_clear and bool(role and location and country)
    if not is_clear and not questions:
        questions = _fallback_questions(role, location, country)
        if not questions:
            is_clear = True
    if is_clear:
        questions = []

    return {
        "role": role, "location": location, "country": country,
        "seniority": parsed.seniority, "work_mode": parsed.work_mode,
        "is_clear": is_clear, "clarification_questions": questions,
        "assumptions": parsed.assumptions,
        "run_notes": [f"intake: clear={is_clear} role={role!r} location={location!r} country={country!r}"],
    }


def _as_answer_list(raw, n: int) -> list[str]:
    items = [raw] if isinstance(raw, str) else list(raw) if isinstance(raw, (list, tuple)) else []
    items = [str(x).strip() for x in items][:n]
    return items + [""] * (n - len(items))


def clarify_request(state: AgentState) -> dict:
    """Pause and wait for the user. Keep free of side effects: on resume this node re-runs from the top."""
    questions = state["clarification_questions"]
    rounds = state.get("clarification_rounds", 0)
    raw = interrupt({"questions": questions, "round": rounds + 1})
    answers = _as_answer_list(raw, len(questions))
    return {
        "qa_history": [{"question": q, "answer": a} for q, a in zip(questions, answers)],
        "clarification_rounds": rounds + 1,
    }


# ---------------------------------------------------------------- planning
def _clean_list(items, limit: int, drop_generic: bool = False) -> list[str]:
    out, seen = [], set()
    for x in items or []:
        s = " ".join(str(x).split()).strip()
        key = s.lower()
        if not s or key in seen or (drop_generic and key in GENERIC_SINGLE_WORDS):
            continue
        seen.add(key)
        out.append(s)
    return out[:limit]


def _fallback_plan(role: str, seniority) -> SearchPlan:
    title = f"{seniority} {role}" if seniority and seniority.lower() not in role.lower() else role
    return SearchPlan(title_variants=[title], relevance_keywords=[role.lower()],
                      rationale="fallback plan: user's role only")


def plan_search(state: AgentState) -> dict:
    role = state["role"]
    ctx = {"role": role, "location": state["location"], "country": state["country"],
           "seniority": state.get("seniority"), "work_mode": state.get("work_mode"),
           "clarifications": state.get("qa_history", [])}
    out: dict = {}
    notes = []
    try:
        plan = structured_call(SearchPlan, [SystemMessage(PLANNER_SYSTEM),
                                            HumanMessage(json.dumps(ctx, ensure_ascii=False))])
    except StructuredOutputError as e:
        log.warning("planner failed: %s", e)
        plan = _fallback_plan(role, state.get("seniority"))
        out["errors"] = [f"search planning failed, used fallback plan: {e}"]
        notes.append("plan: LLM planning failed; searching only the user's role")

    titles = _clean_list(plan.title_variants, 4)
    if not any(role.lower() in t.lower() for t in titles):
        titles.insert(0, role)
    titles = titles[:config.MAX_QUERIES_PER_ATTEMPT]
    keywords = [k.lower() for k in _clean_list(plan.relevance_keywords, 4, drop_generic=True)] or [role.lower()]
    taken = {t.lower() for t in titles}
    broader_titles = [t for t in _clean_list(plan.broader_title_variants, 3) if t.lower() not in taken]
    broader_keywords = [k.lower() for k in _clean_list(plan.broader_relevance_keywords, 3, drop_generic=True)]

    out.update(
        search_plan={"title_variants": titles, "broader_title_variants": broader_titles,
                     "relevance_keywords": keywords, "broader_relevance_keywords": broader_keywords,
                     "rationale": plan.rationale},
        search_params={"titles": titles, "keywords": keywords,
                       "max_days_old": config.DATE_WINDOWS[0], "level": 0},
        retries_used=0,
        run_notes=notes + [f"plan: titles={titles} keywords={keywords} broader_titles={broader_titles}"],
    )
    return out


# ---------------------------------------------------------------- fetching (tool calling)
def _pick_queries(state: AgentState, params: dict) -> tuple[list[str], str]:
    """Let the model choose which planned title queries to run via tool calls. Code validates its choices."""
    titles = params["titles"]
    keywords = [k.lower() for k in params["keywords"]]
    allowed_titles = {t.lower() for t in titles}
    chosen: list[str] = []
    note = ""
    payload = {"title_queries": titles, "location": state["location"],
               "country": state["country"], "max_days_old": params["max_days_old"]}
    try:
        ai = get_llm().bind_tools([search_jobs]).invoke(
            [SystemMessage(FETCH_SYSTEM), HumanMessage(json.dumps(payload, ensure_ascii=False))])
        for call in getattr(ai, "tool_calls", None) or []:
            if call.get("name") != "search_jobs":
                continue
            role = str((call.get("args") or {}).get("role", "")).strip()
            on_topic = role.lower() in allowed_titles or any(k in role.lower() for k in keywords)
            if role and on_topic and role.lower() not in {c.lower() for c in chosen}:
                chosen.append(role)
    except Exception as e:  # noqa: BLE001 - any model/network failure falls back to planned titles
        log.warning("tool-calling step failed: %s", type(e).__name__)
        note = f"fetch: model tool-calling failed ({type(e).__name__}); used planned titles"
    if not chosen:
        note = note or "fetch: model emitted no usable tool calls; used planned titles"
        chosen = list(titles)
    return chosen[:config.MAX_QUERIES_PER_ATTEMPT], note


def fetch_postings(state: AgentState) -> dict:
    params = state["search_params"]
    attempt_no = state.get("retries_used", 0) + 1
    queries, note = _pick_queries(state, params)
    notes = [f"fetch attempt {attempt_no}: queries={queries} max_days_old={params['max_days_old']}"]
    if note:
        notes.append(note)

    raw: list[dict] = []
    attempts: list[dict] = []
    errors: list[str] = []
    any_ok, fatal, stop, collected = False, None, False, 0
    source = state.get("data_source")

    for role in queries:
        for page in range(1, config.MAX_PAGES_PER_QUERY + 1):
            res = search_jobs.invoke({
                "role": role, "location": state["location"], "country": state["country"],
                "page": page, "results_per_page": config.PAGE_SIZE,
                "max_days_old": params["max_days_old"], "salary_min": None,
            })
            attempts.append({
                "attempt": attempt_no, "role": role, "page": page, "max_days_old": params["max_days_old"],
                "ok": res["ok"], "returned": res["returned"], "total_available": res["total_available"],
                "cached": res["cached"], "error_kind": res["error_kind"],
            })
            if not res["ok"]:
                errors.append(f"search_jobs('{role}', page {page}) failed: {res['error_kind']}: {res['error']}")
                if res["error_kind"] in STOP_KINDS:
                    fatal, stop = res["error"], True
                elif res["error_kind"] == "rate_limit":
                    stop = True
                break
            any_ok = True
            source = res["source"]
            raw.extend(res["postings"])
            collected += res["returned"]
            if (res["returned"] < config.PAGE_SIZE
                    or page * config.PAGE_SIZE >= res["total_available"]
                    or collected >= config.TARGET_POSTINGS):
                break
        if stop or collected >= config.TARGET_POSTINGS:
            break

    if source == "MOCK":
        notes.append("WARNING: postings come from the MOCK tool, not the live API")
    notes.append(f"fetch attempt {attempt_no}: collected {collected} raw postings, api_ok={any_ok}")
    out = {"raw_postings": raw, "search_attempts": attempts, "last_attempt_api_ok": any_ok,
           "data_source": source, "errors": errors, "run_notes": notes}
    if fatal:
        out["fatal_error"] = fatal
    return out


# ---------------------------------------------------------------- normalize / dedupe / relevance
def normalize_dedupe(state: AgentState) -> dict:
    raw = state.get("raw_postings", [])
    normalized, malformed = [], 0
    for r in raw:
        try:
            normalized.append(normalize_posting(r))
        except Exception:  # noqa: BLE001 - one bad record must not kill the run
            malformed += 1
    unique, stats = deduplicate(normalized)
    keywords = state["search_params"]["keywords"]
    relevant = [p for p in unique if is_relevant_title(p["norm_title"], keywords)]
    core_kw = state["search_plan"]["relevance_keywords"]
    for p in relevant:   # which postings match the planned titles vs only the broadened ones
        p["match_level"] = "core" if is_relevant_title(p["norm_title"], core_kw) else "broadened"
    stats.update(raw=len(raw), malformed=malformed,
                 irrelevant_removed=len(unique) - len(relevant), unique_relevant=len(relevant),
                 core_matches=sum(1 for p in relevant if p["match_level"] == "core"))
    out = {"unique_postings": relevant, "dedupe_stats": stats, "run_notes": [f"dedupe: {stats}"]}
    if malformed:
        out["errors"] = [f"{malformed} malformed posting(s) skipped during normalization"]
    return out


# ---------------------------------------------------------------- broaden
def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen, out = set(), []
    for x in items:
        if x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def broaden_search(state: AgentState) -> dict:
    """Widen the date window and add related titles. Never touches role, location or seniority."""
    plan = state["search_plan"]
    params = dict(state["search_params"])
    level = params["level"] + 1
    days = config.DATE_WINDOWS[min(level, len(config.DATE_WINDOWS) - 1)]
    if level == 1:
        titles = plan["title_variants"][:2] + plan["broader_title_variants"][:2]
        keywords = list(params["keywords"])
    else:
        titles = plan["title_variants"][:1] + plan["broader_title_variants"][:3]
        keywords = list(params["keywords"]) + plan["broader_relevance_keywords"]
    params.update(level=level, max_days_old=days,
                  titles=_dedupe_keep_order(titles)[:config.MAX_QUERIES_PER_ATTEMPT],
                  keywords=_dedupe_keep_order(keywords))
    note = (f"broaden {level}: date window {days} days, titles={params['titles']}, "
            f"relevance keywords={params['keywords']}")
    return {"search_params": params, "retries_used": state.get("retries_used", 0) + 1, "run_notes": [note]}


# ---------------------------------------------------------------- analysis (STUB for Block 4)
def analyze_market(state: AgentState) -> dict:
    n = len(state.get("unique_postings", []))
    params = state.get("search_params", {})
    limits: list[str] = []
    if n == 0:
        limits.append("No relevant postings were found, so no market analysis is possible.")
    elif n < config.MIN_POSTINGS:
        limits.append(f"Only {n} unique relevant postings were found (target minimum {config.MIN_POSTINGS}) "
                      f"after {state.get('retries_used', 0)} broadening attempt(s); findings are directional only.")
    if params.get("level", 0) > 0:
        limits.append(f"Search was broadened {params['level']}x (date window {params['max_days_old']} days, "
                      f"titles {params['titles']}); results may include roles beyond the exact request.")
    if not state.get("last_attempt_api_ok", True):
        limits.append("The jobs API failed on the last attempt; the data may be incomplete.")
    if state.get("data_source") == "MOCK":
        limits.append("MOCK data was used. These are not real postings.")
    return {"limitations": limits, "run_notes": [f"analyze_market (stub): {n} postings ready for analysis"]}



def analyze_market(state: AgentState) -> dict:
    """Demand + compensation + skills. Stats are pure Python; the LLM only extracts skills, in batches."""
    unique = state.get("unique_postings", [])
    if unique:
        per_posting, stats = extract_skills(unique)
    else:
        per_posting, stats = {}, {"batches": 0, "llm_batches_ok": 0, "fallback_postings": 0, "postings": 0}
    analysis = build_analysis(state, per_posting, stats)
    return {"analysis": analysis, "limitations": analysis["limitations"],
            "run_notes": [f"analyze: {len(unique)} postings, {stats['batches']} skill batch(es), "
                          f"{stats['llm_batches_ok']} LLM ok, {stats['fallback_postings']} postings on vocabulary fallback"]}


def generate_report(state: AgentState) -> dict:
    """LLM writes the wording; code owns numbers, confidence and outlook (see report.assemble_brief)."""
    a = state["analysis"]
    draft, errs = None, []
    if a["demand"]["unique_relevant"] > 0:
        payload = {
            "role": a["role"], "location": a["location"],
            "facts": [{"fact_id": k, "text": v["text"]} for k, v in a["facts"].items()],
            "hiring_outlook": {"rating": a["outlook"]["rating"], "basis": a["outlook"]["reason"]},
            "limitations": a["limitations"], "allowed_titles": a["allowed_titles"],
        }
        try:
            result = structured_call(BriefDraft, [SystemMessage(BRIEF_SYSTEM),
                                                  HumanMessage(json.dumps(payload, ensure_ascii=False))])
            if isinstance(result, BriefDraft):
                draft = result
            else:
                errs.append("Brief narrative generation returned an unexpected type; used deterministic text")
        except StructuredOutputError as e:
            errs.append(f"Brief narrative generation failed; used deterministic text ({e})")
    brief, warnings = assemble_brief(state, a, draft, errs)
    return {"brief": brief.model_dump(), "errors": errs,
            "run_notes": [f"generate_report: llm_draft={'yes' if draft else 'no'} warnings={len(warnings)}"]}


def validate_report(state: AgentState) -> dict:
    """Re-validate the brief against its schema and the computed analysis, then render JSON + Markdown."""
    try:
        brief = MarketBrief.model_validate(state["brief"])
    except ValidationError as e:
        msg = f"Brief failed schema validation: {e.error_count()} error(s)"
        return {"fatal_error": msg, "errors": [msg]}
    issues = check_brief(brief, state["analysis"], state)
    return {"report_md": render_markdown(brief), "report_json": brief.model_dump_json(indent=2),
            "errors": issues, "run_notes": [f"validate_report: {len(issues)} issue(s)"]}









def abort_request(state: AgentState) -> dict:
    msg = state.get("fatal_error") or (
        f"Request still unclear after {state.get('clarification_rounds', 0)} clarification round(s); no search was run."
    )
    return {"errors": [msg], "run_notes": ["aborted: " + msg]}