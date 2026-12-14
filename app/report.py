"""Assemble the final MarketBrief. The LLM draft supplies wording for explanations, summary, title and tips;
findings, numbers, confidence and the outlook rating always come from the computed analysis."""
from __future__ import annotations

import logging

from app.analysis import numbers_in, salary_confidence, ungrounded_numbers
from app.schemas import BriefDraft, HiringOutlook, Insight, MarketBrief, QA, Recommendations, RunNotes

log = logging.getLogger(__name__)


def _flag(warnings: list[str], where: str, bad: list[float], fallback: str) -> None:
    """Record that model text was rejected. The rejected numbers go to the log, not into the report."""
    log.warning("%s: ungrounded numbers %s in model text", where, bad)
    warnings.append(f"{where}: model text contained {len(bad)} number(s) not found in the computed facts; "
                    f"{fallback} used")


def _salary_figures(a: dict) -> set[int]:
    s = a["salary"]
    return {round(s[k]) for k in ("lowest", "highest", "median", "p25", "p75") if s.get(k)}


def default_summary(a: dict) -> str:
    d = a["demand"]
    if d["unique_relevant"] == 0:
        return f"No relevant postings were found for {a['role']} in {a['location']}, so no market conclusions can be drawn."
    return (f"{d['unique_relevant']} unique relevant postings from {d['distinct_employers']} employers were analysed for "
            f"{a['role']} in {a['location']}. Outlook: {a['outlook']['rating']}. {a['outlook']['reason']}")


def salary_band_text(a: dict) -> str:
    s = a["salary"]
    if not s["band_available"]:
        return f"No band recommended: only {s['usable_count']} postings disclose usable pay."
    core = f"{s['currency']} {s['p25']:,.0f} - {s['p75']:,.0f} per year (middle 50%; median {s['median']:,.0f})"
    if salary_confidence(s["usable_count"], s["disclosure_pct"]) == "Low":
        return (f"Indicative only, Low confidence: {core}, from just {s['usable_count']} postings that disclose pay "
                f"({s['disclosure_pct']}% disclosure). Too few to benchmark; confirm against the client's own data.")
    return f"{core}, from {s['usable_count']} postings that disclose pay"


def default_recommendations(a: dict) -> list[str]:
    recs = []
    top = a["skills"]["top"][:3]
    if top:
        recs.append("Lead the job description with: " + ", ".join(f"{x['skill']} ({x['pct']}% of postings)" for x in top) + ".")
    if a["salary"]["band_available"]:
        recs.append("Treat the disclosed pay range as a reference point and compare the client's budget against it.")
    else:
        recs.append("Pay data is too thin to benchmark; ask the client for their budget and treat any range as unverified.")
    if a["demand"]["broadened_matches"] or a["demand"]["unique_relevant"] < 15:
        recs.append("Treat these findings as directional and re-run with a longer date window or more title variants.")
    return recs


def assemble_brief(state: dict, a: dict, draft: BriefDraft | None, extra_errors: list[str]) -> tuple[MarketBrief, list[str]]:
    facts, allowed, warnings = a["facts"], a["allowed_numbers"], []

    # ---- insights: findings/confidence/evidence are computed; the model may only reword the explanation
    drafted = {}
    if draft is not None:
        for ins in draft.insights:
            if ins.fact_id in facts and ins.fact_id not in drafted:
                drafted[ins.fact_id] = ins

    insights = []
    for fid, f in facts.items():
        explanation = f["meaning"]
        d = drafted.get(fid)
        if d and d.explanation.strip():
            bad = ungrounded_numbers(d.explanation, allowed)
            if bad:
                _flag(warnings, f"insight '{fid}'", bad, "deterministic explanation")
            else:
                explanation = d.explanation.strip()
        insights.append(Insight(finding=f["text"], confidence=f["confidence"],
                                evidence_count=f["evidence_count"], explanation=explanation))

    # ---- summary
    summary = default_summary(a)
    if draft and draft.summary.strip():
        bad = ungrounded_numbers(draft.summary, allowed)
        if bad:
            _flag(warnings, "summary", bad, "deterministic summary")
        else:
            summary = draft.summary.strip()

    # ---- recommended title
    title = a["default_title"]
    if draft:
        for t in a["allowed_titles"]:
            if t.lower() == draft.recommended_title.strip().lower():
                title = t
                break

    # ---- search / hiring tips (always defined, with or without a draft)
    tips: list[str] = []
    low_pay = (not a["salary"]["band_available"]
               or salary_confidence(a["salary"]["usable_count"], a["salary"]["disclosure_pct"]) == "Low")
    pay_figures = _salary_figures(a)
    if draft:
        for t in draft.search_recommendations[:4]:
            t = t.strip()
            if not t or ungrounded_numbers(t, allowed):
                continue
            if low_pay and any(round(x) in pay_figures for x in numbers_in(t)):
                warnings.append("a recommendation quoting a low-confidence salary figure was dropped")
                continue
            tips.append(t)
    if not tips:
        tips = default_recommendations(a)

    # ---- outlook reason (the rating itself is always the computed one)
    reason = a["outlook"]["reason"]
    if draft and draft.outlook_reason.strip():
        bad = ungrounded_numbers(draft.outlook_reason, allowed)
        if bad:
            _flag(warnings, "outlook reason", bad, "deterministic reason")
        else:
            reason = draft.outlook_reason.strip()

    # ---- run notes
    attempts = state.get("search_attempts", [])
    terms: list[str] = []
    for at in attempts:
        if at["role"] not in terms:
            terms.append(at["role"])
    notes = RunNotes(
        original_request=state.get("original_request", ""),
        clarifications=[QA(question=q["question"], answer=q["answer"]) for q in state.get("qa_history", [])],
        search_terms=terms,
        api_calls=sum(1 for x in attempts if not x["cached"]),
        raw_postings_retrieved=len(state.get("raw_postings", [])),
        unique_postings_analyzed=len(state.get("unique_postings", [])),
        data_source=state.get("data_source") or "none",
        assumptions=list(state.get("assumptions", [])) + a["assumptions"],
        limitations=list(a["limitations"]),
        warnings_and_errors=list(state.get("errors", [])) + extra_errors + warnings,
        methodology=a["methodology"],
    )
    brief = MarketBrief(
        role=a["role"], location=a["location"], summary=summary, insights=insights,
        recommendations=Recommendations(
            job_title=title, salary_band=salary_band_text(a),
            top_skills=[x["skill"] for x in a["skills"]["top"][:8]], search_recommendations=tips),
        hiring_outlook=HiringOutlook(rating=a["outlook"]["rating"], reason=reason),
        run_notes=notes)
    return brief, warnings


def check_brief(brief: MarketBrief, a: dict, state: dict) -> list[str]:
    issues = []
    n = len(state.get("unique_postings", []))
    if brief.run_notes.unique_postings_analyzed != n:
        issues.append("run_notes.unique_postings_analyzed does not match the postings analysed")
    if brief.hiring_outlook.rating != a["outlook"]["rating"]:
        issues.append("hiring outlook rating differs from the computed rating")
    for ins in brief.insights:
        if ins.evidence_count > n:
            issues.append(f"insight evidence_count {ins.evidence_count} exceeds postings analysed ({n})")
    return issues


def render_markdown(b: MarketBrief) -> str:
    cell = lambda t: t.replace("|", "/").replace("\n", " ")   # noqa: E731
    L = [f"# Talent Market Brief: {b.role} in {b.location}", "", "## Summary", b.summary, "",
         f"## Hiring outlook: {b.hiring_outlook.rating}", b.hiring_outlook.reason, "", "## Insights", "",
         "| # | Finding | Confidence | Postings behind it |", "|---|---|---|---|"]
    for i, ins in enumerate(b.insights, 1):
        L.append(f"| {i} | {cell(ins.finding)} | {ins.confidence} | {ins.evidence_count} |")
    L += ["", "### What each insight means", ""]
    L += [f"{i}. {ins.explanation}" for i, ins in enumerate(b.insights, 1)]
    r = b.recommendations
    L += ["", "## Recommendations", "", f"- **Suggested job title:** {r.job_title}", f"- **Salary band:** {r.salary_band}",
          f"- **Skills to lead with:** {', '.join(r.top_skills) or 'none identified'}"]
    L += [f"- {t}" for t in r.search_recommendations]
    n = b.run_notes
    L += ["", "## Run notes", "", f"- **Request:** {n.original_request}"]
    if n.clarifications:
        L += [f"- **Clarification:** {c.question} -> {c.answer or '(no answer)'}" for c in n.clarifications]
    else:
        L.append("- **Clarification:** none needed")
    L += [f"- **Data source:** {n.data_source}", f"- **Search terms:** {', '.join(n.search_terms) or 'none'}",
          f"- **API calls:** {n.api_calls} | **Raw results:** {n.raw_postings_retrieved} | **Unique postings analysed:** {n.unique_postings_analyzed}"]
    for title, items in (("Assumptions", n.assumptions), ("Limitations", n.limitations),
                         ("Warnings and errors", n.warnings_and_errors), ("Method", n.methodology)):
        if items:
            L += ["", f"**{title}**", ""] + [f"- {x}" for x in items]
    return "\n".join(L) + "\n"