"""Deterministic fake postings for tests. Never used unless USE_MOCK_JOBS=true."""
import random

_COMPANIES = ["Acme Tech", "Globex", "Initech", "Umbrella Labs", "Hooli", "Stark Systems",
              "Wayne Data", "Soylent", "Vandelay", "Pied Piper"]
_SKILLS = ["Python", "Django", "FastAPI", "Postgres", "AWS", "Docker", "Kubernetes",
           "Redis", "SQL", "Node.js", "JS", "Kafka"]


def _make(i: int, role: str, location: str, rng: random.Random) -> dict:
    skills = ", ".join(rng.sample(_SKILLS, 4))
    has_salary = rng.random() < 0.6
    base = rng.randint(8, 35) * 100_000
    return {
        "source": "MOCK",
        "source_job_id": f"mock-{i}",
        "title": f"{role} {'Senior' if i % 5 == 0 else ''}".strip(),
        "company": _COMPANIES[i % len(_COMPANIES)],
        "location": location,
        "location_area": [location],
        "salary_min": float(base) if has_salary else None,
        "salary_max": float(base * 1.25) if has_salary else None,
        "salary_is_predicted": has_salary and rng.random() < 0.15,
        "created": "2026-12-01T00:00:00Z",
        "url": f"https://example.invalid/mock/{i}",
        "description": f"We need experience with {skills}.",
        "contract_time": "full_time",
        "contract_type": None,
        "category": "IT Jobs",
    }


def mock_search(role: str, location: str, page: int, per_page: int, total: int) -> tuple[list[dict], int]:
    rng = random.Random(f"{role}|{location}")
    items: list[dict] = []
    for i in range(total):
        if i % 10 == 9 and items:
            dup = dict(items[-1])                      # exact repost: same content, new id and url
            dup["source_job_id"] = f"mock-{i}"
            dup["url"] = f"https://example.invalid/mock/{i}"
            items.append(dup)
        else:
            items.append(_make(i, role, location, rng))
    start = (page - 1) * per_page
    return [dict(p) for p in items[start:start + per_page]], total