"""Two-pass dedupe. Keeps the first posting seen and records the ids merged into it."""
from __future__ import annotations


def deduplicate(postings: list[dict]) -> tuple[list[dict], dict]:
    unique: list[dict] = []
    by_id: dict[tuple, dict] = {}
    by_url: dict[str, dict] = {}
    by_content: dict[tuple, dict] = {}
    exact = repost = 0

    for p in postings:
        id_key = (p.get("source"), p.get("source_job_id")) if p.get("source_job_id") else None
        url_key = p.get("canonical_url")
        content_key = ((p["norm_title"], p["norm_company"], p["norm_location"], p["desc_fp"])
                       if p.get("desc_fp") else None)

        kept = (by_id.get(id_key) if id_key else None) or (by_url.get(url_key) if url_key else None)
        if kept is not None:
            exact += 1
        elif content_key and content_key in by_content:
            kept = by_content[content_key]
            repost += 1

        if kept is not None:
            jid = p.get("source_job_id")
            if jid and jid not in kept["merged_ids"]:
                kept["merged_ids"].append(jid)
            continue

        item = {**p, "merged_ids": []}
        unique.append(item)
        if id_key:
            by_id[id_key] = item
        if url_key:
            by_url[url_key] = item
        if content_key:
            by_content[content_key] = item

    stats = {"input": len(postings), "exact_duplicates": exact,
             "repost_duplicates": repost, "unique": len(unique)}
    return unique, stats