import argparse
import json
import logging
import pathlib
import sys
import uuid

from langgraph.types import Command

from app.graph import build_graph

logging.basicConfig(level=logging.WARNING)


def show(out: dict) -> None:
    print("\n=== Search ===")
    print("data_source:", out.get("data_source"), "| retries_used:", out.get("retries_used"))
    for a in out.get("search_attempts", []):
        print(f"  attempt {a['attempt']} '{a['role']}' p{a['page']} days<={a['max_days_old']} -> ok={a['ok']} "
              f"returned={a['returned']} total={a['total_available']} cached={a['cached']} {a['error_kind'] or ''}")
    print("dedupe_stats:", out.get("dedupe_stats"))
    print("\n=== Run notes ===")
    for n in out.get("run_notes", []):
        print(" -", n)
    print("\n=== Errors ===", out.get("errors"))
    print("\n" + (out.get("report_md") or "NO REPORT GENERATED (run aborted, see errors)"))


def save_outputs(out: dict, folder: str) -> None:
    d = pathlib.Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    (d / "brief.json").write_text(out.get("report_json", ""), encoding="utf-8")
    (d / "brief.md").write_text(out.get("report_md", ""), encoding="utf-8")
    (d / "clarification.json").write_text(
        json.dumps({"questions_and_answers": out.get("qa_history", [])}, indent=2, ensure_ascii=False), encoding="utf-8")
    keys = ("original_request", "data_source", "search_plan", "search_attempts", "dedupe_stats",
            "limitations", "errors", "run_notes", "assumptions")
    (d / "run_log.json").write_text(
        json.dumps({k: out.get(k) for k in keys}, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"\nSaved run to {d}/")


def run(request: str, thread_id: str | None = None) -> dict:
    graph = build_graph()
    cfg = {"configurable": {"thread_id": thread_id or f"run-{uuid.uuid4().hex[:8]}"}}
    out = graph.invoke({"original_request": request}, cfg)
    while out.get("__interrupt__"):
        payload = out["__interrupt__"][0].value
        snap = graph.get_state(cfg)
        print(f"\n--- Agent paused (round {payload['round']}) | thread={cfg['configurable']['thread_id']} "
              f"| checkpointed, next node: {snap.next} ---")
        answers = [input(f"{i}. {q}\n> ") for i, q in enumerate(payload["questions"], 1)]
        out = graph.invoke(Command(resume=answers), cfg)   # same thread_id
    show(out)
    return out


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("request", nargs="*")
    ap.add_argument("--save", help="folder to write brief.json, brief.md, clarification.json, run_log.json")
    args = ap.parse_args()
    result = run(" ".join(args.request) or input("Hiring request: "))
    if args.save:
        save_outputs(result, args.save)