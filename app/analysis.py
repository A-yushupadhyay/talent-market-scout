"""Demand analysis, hiring outlook, and the 'facts' the brief is built from. Every number the brief states
is computed here; the LLM is only allowed to reuse them (see ungrounded_numbers)."""
from __future__ import annotations

import re
from collections import Counter

from app import config
from app.salary import salary_analysis
from app.skills import skills_analysis
from app.tools import CURRENCY_BY_COUNTRY

LEVELS = ["Low", "Medium", "High"]
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
FREE_NUMBER_LIMIT = 10        # small counts ("top 5") are not policed; anything larger must come from the facts
CONCENTRATION_SHARE = 0.15    # one employer holding at least this share of postings is flagged


# ------------------------------------------------------------ confidence rules
def cap_confidence(level: str, cap: str) -> str:
    return LEVELS[min(LEVELS.index(level), LEVELS.index(cap))]


def confidence_by_count(n: int) -> str:
    return "High" if n >= 20 else "Medium" if n >= 8 else "Low"


def salary_confidence(usable: int, disclosure_pct: int) -> str:
    level = "High" if usable >= 30 else "Medium" if usable >= 15 else "Low"
    return cap_confidence(level, "Medium") if disclosure_pct < 25 else level


# ------------------------------------------------------------ number grounding
def _numbers(text: str) -> set[float]:
    out = set()
    for m in _NUM.findall(text or ""):
        try:
            out.add(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def numbers_in(*texts: str) -> list[float]:
    found: set[float] = set()
    for t in texts:
        found |= _numbers(t)
    return sorted(found)


def ungrounded_numbers(text: str, allowed) -> list[float]:
    allowed_set = set(allowed)
    return sorted(x for x in _numbers(text) if x > FREE_NUMBER_LIMIT and x not in allowed_set)


# ------------------------------------------------------------ demand
def demand_analysis(unique: list[dict], raw_count: int, attempts: list[dict]) -> dict:
    n = len(unique)
    dated = [p for p in unique if p.get("age_days") is not None]
    recent = [p for p in dated if p["age_days"] <= config.RECENT_DAYS]
    employers: Counter = Counter()
    emp_names: dict[str, str] = {}
    unknown = 0
    locations: Counter = Counter()
    loc_names: dict[str, str] = {}
    for p in unique:
        key = p.get("norm_company")
        if not key or key == "unknown":
            unknown += 1
        else:
            employers[key] += 1
            emp_names.setdefault(key, p.get("company") or key)
        lk = p.get("norm_location") or "unknown"
        locations[lk] += 1
        loc_names.setdefault(lk, p.get("location") or lk)
    core = sum(1 for p in unique if p.get("match_level", "core") == "core")
    primary_total = next((a["total_available"] for a in attempts
                          if a["attempt"] == 1 and a["page"] == 1 and a["ok"]), None)
    top5 = employers.most_common(5)
    return {
        "raw_results": raw_count, "unique_relevant": n, "core_matches": core, "broadened_matches": n - core,
        "dated": len(dated), "recent": len(recent), "recent_days": config.RECENT_DAYS,
        "distinct_employers": len(employers), "unknown_employer": unknown,
        "top_employers": [{"employer": emp_names[k], "postings": c} for k, c in top5],
        "top5_share_pct": round(100 * sum(c for _, c in top5) / n) if n else 0,
        "locations": [{"location": loc_names[k], "postings": c} for k, c in locations.most_common(5)],
        "api_reported_total_primary_query": primary_total,
    }


def compute_outlook(d: dict) -> dict:
    """Transparent demand-side rule. It is a proxy: Adzuna gives no candidate-supply data."""
    core, emp = d["core_matches"], d["distinct_employers"]
    if core < 8:
        return {"rating": "Hard to fill",
                "reason": f"Only {core} exact-title postings were found (fewer than 8), which points to a niche role or thin market."}
    if emp >= 12:
        return {"rating": "Competitive",
                "reason": f"{emp} distinct employers are hiring for this profile ({core} exact-title postings)."}
    return {"rating": "Favourable",
            "reason": f"Only {emp} employers are hiring ({core} exact-title postings), so competition for candidates looks limited."}


# ------------------------------------------------------------ facts
def _skill_line(x: dict, n: int) -> str:
    e = x.get("employers", 0)
    return f"{x['skill']} ({x['postings']} of {n} postings, {x['pct']}%, {e} employer{'s' if e != 1 else ''})"


def build_facts(d: dict, s: dict, sk: dict) -> dict:
    n = d["unique_relevant"]
    cur = s["currency"]
    if n == 0:
        return {"demand_volume": {
            "text": "No relevant postings were found for this request.", "evidence_count": 0, "confidence": "Low",
            "meaning": "There is no posting evidence to describe this market; treat it as unknown or very niche."}}
    facts: dict[str, dict] = {}

    # --- demand volume
    conf = confidence_by_count(n)
    if d["broadened_matches"] > d["core_matches"]:
        conf = cap_confidence(conf, "Low")     # most postings came from broadened keywords
    text = (f"{n} unique relevant postings found ({d['core_matches']} exact-title matches, "
            f"{d['broadened_matches']} from broadened search), from {d['raw_results']} raw results.")
    if d["api_reported_total_primary_query"] is not None:
        text += f" The jobs API reported {d['api_reported_total_primary_query']} matches for the primary title query."
    facts["demand_volume"] = {
        "text": text, "evidence_count": n, "confidence": conf,
        "meaning": "This counts postings actually fetched and kept after title-relevance filtering; true market "
                   "volume is at least this large when the API reports more matches than were fetched."}

    # --- recency
    if d["dated"]:
        facts["recency"] = {
            "text": f"{d['recent']} of {d['dated']} postings with a posting date were published in the last {d['recent_days']} days.",
            "evidence_count": d["dated"], "confidence": confidence_by_count(d["dated"]),
            "meaning": "A high recent share suggests active hiring; mostly older postings suggest slower or stale demand."}

    # --- employers
    if d["top_employers"]:
        names = ", ".join(f"{e['employer']} ({e['postings']})" for e in d["top_employers"])
        facts["employers"] = {
            "text": f"{d['distinct_employers']} distinct employers; most active: {names}. The top 5 account for {d['top5_share_pct']}% of postings.",
            "evidence_count": n, "confidence": confidence_by_count(n),
            "meaning": "A few dominant employers mean demand depends on their hiring cycles; many small ones indicate a broad market."}

    # --- locations
    if d["locations"]:
        locs = "; ".join(f"{x['location']} ({x['postings']})" for x in d["locations"])
        facts["locations"] = {
            "text": f"Postings by location: {locs}.", "evidence_count": n, "confidence": confidence_by_count(n),
            "meaning": "Shows where relevant openings are concentrated within the searched area."}

    # --- salary
    pred = s["excluded"]["predicted"]
    if s["band_available"]:
        facts["salary"] = {
            "text": (f"Disclosed annual pay ({cur}): middle 50% {s['p25']:,.0f} to {s['p75']:,.0f}, median {s['median']:,.0f}, "
                     f"range {s['lowest']:,.0f} to {s['highest']:,.0f}, from {s['usable_count']} postings. "
                     f"{s['disclosure_pct']}% of relevant postings disclose pay; {pred} predicted estimates were excluded."),
            "evidence_count": s["usable_count"], "confidence": salary_confidence(s["usable_count"], s["disclosure_pct"]),
            "meaning": "Pay figures reflect only the minority of postings that disclose pay, which may not represent the whole market."}
    else:
        facts["salary"] = {
            "text": (f"Only {s['usable_count']} of {n} relevant postings disclose usable pay ({s['disclosure_pct']}% disclosure; "
                     f"{pred} predicted estimates excluded), so no salary band can be stated."),
            "evidence_count": s["usable_count"], "confidence": "Low",
            "meaning": "Pay transparency is too low to benchmark compensation from postings alone."}

    # --- skills (function level, NOT inside the salary else)
    if sk["top"]:
        with_skills = n - sk["with_no_skills"]
        listing = "; ".join(_skill_line(x, n) for x in sk["top"][:6])
        conf = cap_confidence(confidence_by_count(n), "Medium")
        if with_skills < n / 2:
            conf = "Low"      # snippets rarely state requirements: most postings yielded no skill at all
        facts["skills"] = {
            "text": (f"Most requested skills (counted once per posting, from description snippets; ranked by the number of "
                     f"distinct employers naming them): {listing}. "
                     f"At least one skill was found in {with_skills} of {n} postings."),
            "evidence_count": with_skills, "confidence": conf,
            "meaning": "Counts come from truncated description snippets, so true requirement frequency is likely higher."}
    return facts


def _limitations(state: dict, d: dict, s: dict, sk: dict) -> list[str]:
    out: list[str] = []
    n = d["unique_relevant"]
    if n == 0:
        out.append("No relevant postings were found, so no market analysis is possible.")
    elif n < config.MIN_POSTINGS:
        out.append(f"Only {n} unique relevant postings were found (target minimum {config.MIN_POSTINGS}) after "
                   f"{state.get('retries_used', 0)} broadening attempt(s); findings are directional only.")
    params = state.get("search_params", {})
    if params.get("level", 0) > 0:
        out.append(f"Search was broadened {params['level']}x (date window {params['max_days_old']} days, "
                   f"titles {params['titles']}); results may include roles beyond the exact request.")
    if n and d["broadened_matches"]:
        out.append(f"{d['broadened_matches']} of {n} postings matched only through broadened keywords, not the planned titles.")
    if not state.get("last_attempt_api_ok", True):
        out.append("The jobs API failed on the last attempt; the data may be incomplete.")
    if state.get("data_source") == "MOCK":
        out.append("MOCK data was used. These are not real postings.")

    first = [a for a in state.get("search_attempts", []) if a["attempt"] == 1 and a["ok"]]
    reported = d["api_reported_total_primary_query"]
    if first and reported is not None:
        primary_role = first[0]["role"]
        fetched_primary = sum(a["returned"] for a in first if a["role"] == primary_role)
        fetched_all = sum(a["returned"] for a in first)
        queries = len({a["role"] for a in first})
        if fetched_primary < reported:
            out.append(f"The API reported {reported} matches for '{primary_role}', but only the first {fetched_primary} were "
                       f"fetched (page and volume caps); {fetched_all} postings were fetched in total across {queries} title "
                       f"queries, so volume figures are lower bounds.")
    if n:
        top_emp = d["top_employers"][0] if d["top_employers"] else None
        if top_emp and top_emp["postings"] >= 5 and top_emp["postings"] / n >= CONCENTRATION_SHARE:
            out.append(f"{top_emp['employer']} accounts for {top_emp['postings']} of {n} postings "
                       f"({round(100 * top_emp['postings'] / n)}%); its templated postings may skew skill, location and pay figures.")
        out.append("Skills are counted from description snippets truncated at about 500 characters; requirements stated later in a posting are not seen.")
        if not s["band_available"]:
            out.append(f"Only {s['usable_count']} postings disclose usable pay ({s['disclosure_pct']}% disclosure); no salary band is stated.")
        if s["excluded"]["predicted"]:
            out.append(f"{s['excluded']['predicted']} postings carried Adzuna-estimated (predicted) salaries; these were excluded.")
        conv = s["converted"]["monthly"] + s["converted"]["hourly"]
        if conv:
            out.append(f"{conv} salary figure(s) looked monthly or hourly and were converted to annual (assumption).")
        if s["excluded"]["implausible"]:
            out.append(f"{s['excluded']['implausible']} salary figure(s) were implausible or on mixed scales and were excluded.")
        if sk["extraction"]["fallback_postings"]:
            out.append(f"LLM skill extraction was unavailable for {sk['extraction']['fallback_postings']} postings; vocabulary matching only was used for them.")
        out.append("The hiring outlook is a demand-side proxy; no candidate-supply data was available.")
    return out


METHODOLOGY = [
    "Confidence: High = 20+ supporting postings, Medium = 8-19, Low = fewer than 8. "
    "Skills are capped at Medium (snippets) and set to Low when fewer than half of the postings yield any skill. "
    "Results where broadened matches outnumber exact matches are capped at Low.",
    "Salary confidence: High = 30+ usable disclosed salaries, Medium = 15-29, Low = fewer; capped at Medium when under 25% of postings disclose pay. No band is stated with fewer than 5.",
    "Salary: per-posting midpoints; median and middle 50% use linear-interpolation percentiles. Predicted and missing salaries are excluded, never zero.",
    "Salary periods: Adzuna sends no period, so figures are assumed annual; a value is read as monthly (x12) or hourly (x2080) only when the annual reading is implausible for the currency and the conversion is plausible. "
    "A range is excluded when either end is implausible for the currency or the high end is more than 5x the low end.",
    "Skills: counted once per posting and listed by the number of distinct employers naming them (then by postings), so one employer's templated postings cannot dominate the ranking.",
    "Deduplication: same source id or canonical URL, or same title + employer + location + description snippet. Different snippets are kept as separate vacancies.",
    "Hiring outlook rule: under 8 exact-title postings = Hard to fill; 12+ distinct employers = Competitive; otherwise Favourable.",
]


def build_analysis(state: dict, per_posting: dict, skill_stats: dict) -> dict:
    unique = state.get("unique_postings", [])
    n = len(unique)
    currency = CURRENCY_BY_COUNTRY.get(state.get("country"), "USD")
    d = demand_analysis(unique, len(state.get("raw_postings", [])), state.get("search_attempts", []))
    s = salary_analysis(unique, currency)
    sk = skills_analysis(n, per_posting, skill_stats)

    # distinct employers per skill; rank by employer breadth so one employer's templated postings cannot dominate
    employers_by_skill: dict[str, set] = {}
    for idx, found in per_posting.items():
        if 0 <= idx < n:
            emp = unique[idx].get("norm_company") or "unknown"
            for skill in found:
                employers_by_skill.setdefault(skill, set()).add(emp)
    for entry in sk["top"]:
        entry["employers"] = len(employers_by_skill.get(entry["canonical"], ()))
    sk["top"].sort(key=lambda x: (-x["employers"], -x["postings"], x["skill"]))

    outlook = compute_outlook(d)
    facts = build_facts(d, s, sk)
    limits = _limitations(state, d, s, sk)
    role = state.get("role") or ""
    title_counts = Counter((p.get("title") or "").strip() for p in unique if p.get("title"))
    allowed_titles = list(dict.fromkeys(
        [role] + state.get("search_plan", {}).get("title_variants", []) + [t for t, _ in title_counts.most_common(5)]))
    return {
        "role": role, "location": state.get("location") or "", "demand": d, "salary": s, "skills": sk,
        "outlook": outlook, "facts": facts,
        # numbers the model may repeat: facts, outlook basis and the limitations (all computed by code)
        "allowed_numbers": numbers_in(*[f["text"] for f in facts.values()], outlook["reason"], *limits),
        "allowed_titles": allowed_titles, "default_title": role,
        "limitations": limits,
        "assumptions": ["Adzuna salary figures are assumed to be annual unless implausible for the currency."],
        "methodology": METHODOLOGY,
    }