"""Skill extraction. The LLM reads postings in batches, a deterministic vocabulary scan backs it up, and every
skill name goes through one alias map so spelling variants merge. A skill counts once per posting (set per posting)."""
from __future__ import annotations

import json
import logging
import re
from collections import Counter

from langchain_core.messages import HumanMessage, SystemMessage

from app import config
from app.llm import StructuredOutputError, structured_call
from app.prompts.skills import SKILLS_SYSTEM
from app.schemas import SkillExtraction

log = logging.getLogger(__name__)

DISPLAY = {
    "python": "Python", "sql": "SQL", "excel": "Excel", "power bi": "Power BI", "tableau": "Tableau",
    "java": "Java", "javascript": "JavaScript", "typescript": "TypeScript", "react": "React",
    "angular": "Angular", "node.js": "Node.js", "aws": "AWS", "azure": "Azure", "gcp": "GCP",
    "docker": "Docker", "kubernetes": "Kubernetes", "postgresql": "PostgreSQL", "mysql": "MySQL",
    "mongodb": "MongoDB", "redis": "Redis", "kafka": "Kafka", "spark": "Spark", "pyspark": "PySpark",
    "hadoop": "Hadoop", "pandas": "Pandas", "numpy": "NumPy", "machine learning": "Machine Learning",
    "deep learning": "Deep Learning", "tensorflow": "TensorFlow", "pytorch": "PyTorch",
    "scikit-learn": "scikit-learn", "django": "Django", "flask": "Flask", "fastapi": "FastAPI",
    "spring boot": "Spring Boot", "git": "Git", "ci/cd": "CI/CD", "rest api": "REST APIs",
    "graphql": "GraphQL", "linux": "Linux", "looker": "Looker", "snowflake": "Snowflake",
    "bigquery": "BigQuery", "etl": "ETL", "airflow": "Airflow", "statistics": "Statistics",
    "data visualization": "Data Visualization", "sql server": "SQL Server", "c++": "C++", "c#": "C#",
    ".net": ".NET", "go": "Go", "jira": "Jira", "selenium": "Selenium", "terraform": "Terraform",
    "jenkins": "Jenkins", "microservices": "Microservices", "power query": "Power Query", "dax": "DAX",
    "nlp": "NLP", "llm": "LLMs", "langchain": "LangChain",
}
ALIASES = {
    "postgres": "postgresql", "postgre sql": "postgresql", "postgres sql": "postgresql",
    "js": "javascript", "java script": "javascript", "ts": "typescript",
    "node": "node.js", "nodejs": "node.js", "node js": "node.js",
    "reactjs": "react", "react.js": "react", "react js": "react", "angularjs": "angular",
    "amazon web services": "aws", "google cloud": "gcp", "google cloud platform": "gcp",
    "microsoft azure": "azure", "azure cloud": "azure", "k8s": "kubernetes", "ml": "machine learning",
    "golang": "go", "ms excel": "excel", "microsoft excel": "excel", "advanced excel": "excel",
    "powerbi": "power bi", "power-bi": "power bi", "ms power bi": "power bi", "microsoft power bi": "power bi",
    "restful api": "rest api", "restful apis": "rest api", "rest apis": "rest api", "rest api's": "rest api",
    "mssql": "sql server", "ms sql": "sql server", "microsoft sql server": "sql server", "t-sql": "sql server",
    "tsql": "sql server", "mongo": "mongodb", "scikit learn": "scikit-learn", "sklearn": "scikit-learn",
    "ci cd": "ci/cd", "cicd": "ci/cd", "continuous integration": "ci/cd",
    "data viz": "data visualization", "data visualisation": "data visualization",
    "visualization": "data visualization", "visualisation": "data visualization",
    "natural language processing": "nlp", "large language models": "llm", "large language model": "llm",
    "springboot": "spring boot", "dot net": ".net", "dotnet": ".net", "asp.net": ".net",
    "big query": "bigquery", "structured query language": "sql",
}
_TERMS = sorted({*(k for k in DISPLAY if k != "go"), *ALIASES}, key=len, reverse=True)   # "go" is too ambiguous to scan for
_PATTERN = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(t) for t in _TERMS) + r")(?![a-z0-9]|\+|#)", re.I)



DISPLAY.update({
    "devops": "DevOps", "elasticsearch": "Elasticsearch", "lucene": "Lucene", "databricks": "Databricks",
    "informatica idmc": "Informatica IDMC", "pl/sql": "PL/SQL", "autocad": "AutoCAD",
    "autocad civil 3d": "AutoCAD Civil 3D", "cad": "CAD", "ai": "AI", "pe": "PE", "eit": "EIT",
    "epc": "EPC", "gps": "GPS", "aci": "ACI", "gis": "GIS", "bim": "BIM", "revit": "Revit",
})

DISPLAY.update({"erp": "ERP", "api": "API", "apis": "APIs", "sap": "SAP", "crm": "CRM", "sdk": "SDK"})


def display_name(skill: str) -> str:
    if skill in DISPLAY:
        return DISPLAY[skill]
    if len(skill) <= 4 and skill.replace(".", "").isalpha():
        return skill.upper()          # unknown short tokens are almost always acronyms
    return skill.title()









def normalize_skill(raw: str) -> str | None:
    s = re.sub(r"\(.*?\)", " ", raw or "")
    s = re.sub(r"\s+", " ", s.strip().lower()).strip(" ,;:[]").rstrip(".")
    if not s or len(s) > 40 or len(s.split()) > 3:
        return None
    return ALIASES.get(s, s)


def display_name(skill: str) -> str:
    return DISPLAY.get(skill, skill.title())


def scan_skills(text: str) -> set[str]:
    """Deterministic vocabulary scan. Aliases are mapped to canonical names."""
    found = {normalize_skill(m.group(1)) for m in _PATTERN.finditer(text or "")}
    return {s for s in found if s}


def extract_skills(postings: list[dict]) -> tuple[dict[int, set[str]], dict]:
    """Return {posting_index: set of canonical skills} and extraction stats. Batches of config.BATCH_SIZE."""
    per_posting: dict[int, set[str]] = {}
    stats = {"batches": 0, "llm_batches_ok": 0, "fallback_postings": 0, "postings": len(postings)}
    for start in range(0, len(postings), config.BATCH_SIZE):
        batch = postings[start:start + config.BATCH_SIZE]
        stats["batches"] += 1
        payload = [{"id": f"p{start + i}", "title": p.get("title"), "text": (p.get("description") or "")[:600]}
                   for i, p in enumerate(batch)]
        llm_skills: dict[str, list[str]] = {}
        try:
            res = structured_call(SkillExtraction, [SystemMessage(SKILLS_SYSTEM),
                                                    HumanMessage(json.dumps(payload, ensure_ascii=False))])
            for item in res.postings:
                llm_skills.setdefault(item.id, item.skills)
            stats["llm_batches_ok"] += 1
        except StructuredOutputError as e:
            log.warning("skill extraction batch %d failed, using vocabulary scan: %s", stats["batches"], e)
        for i, p in enumerate(batch):
            pid = f"p{start + i}"
            found = scan_skills(f"{p.get('title') or ''}. {p.get('description') or ''}")
            if pid in llm_skills:
                for raw in llm_skills[pid][:15]:
                    s = normalize_skill(raw)
                    if s:
                        found.add(s)
            else:
                stats["fallback_postings"] += 1
            per_posting[start + i] = found
    return per_posting, stats


def _tier(pct: int) -> str:
    if pct >= 50:
        return "Core requirement: named in over half of postings"
    if pct >= 20:
        return "Commonly requested: named in a sizeable minority"
    return "Differentiator: named by a minority of employers"


def skills_analysis(n_postings: int, per_posting: dict[int, set[str]], stats: dict, top_k: int = 15) -> dict:
    counts: Counter = Counter()
    for skills in per_posting.values():
        counts.update(skills)                       # a set per posting, so one count per posting
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
    top = []
    for skill, c in ranked:
        pct = round(100 * c / n_postings) if n_postings else 0
        top.append({"skill": display_name(skill), "canonical": skill, "postings": c, "pct": pct,
                    "importance": _tier(pct)})
    return {"analyzed_postings": n_postings, "with_no_skills": sum(1 for s in per_posting.values() if not s),
            "top": top, "extraction": stats}