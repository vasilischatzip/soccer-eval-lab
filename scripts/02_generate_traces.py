"""
02_generate_traces.py

Runs every query in data/queries.jsonl through the v0 RAG and writes
one trace JSON per query into data/traces/.

Prerequisite:
    python scripts/build_index.py   (build the BM25 + dense index first)
    ANTHROPIC_API_KEY set in .env

Usage:
    python scripts/02_generate_traces.py [--version v0] [--k 5]

Flags:
    --version   System version tag written into each trace (default: v0)
    --k         Number of passages to retrieve per query (default: 5)

The retriever is loaded once and reused across all queries — loading
the embedding model is the slow step (~5s), so we don't want to do it
per query.

Each trace is written immediately after generation so a partial run
can be resumed (existing trace files are skipped by default).
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.rag.retriever import HybridRetriever
from src.runner import load_queries, run_query, save_trace

REPO_ROOT  = Path(__file__).parent.parent
TRACES_DIR = REPO_ROOT / "data" / "traces"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="v0",
                        help="System version tag (default: v0)")
    parser.add_argument("--k", type=int, default=5,
                        help="Number of passages to retrieve (default: 5)")
    parser.add_argument("--resume", action="store_true", default=True,
                        help="Skip queries that already have a trace file (default: True)")
    args = parser.parse_args()

    queries = load_queries()
    print(f"Loaded {len(queries)} queries")

    # Skip queries that already have a SUCCESSFUL trace (non-empty response_text)
    if args.resume:
        existing = set()
        for p in TRACES_DIR.glob("*.json"):
            try:
                t = json.loads(p.read_text(encoding="utf-8"))
                if t.get("response_text"):  # only count traces with actual content
                    existing.add(t["query_id"])
            except Exception:
                pass
        pending = [q for q in queries if q.query_id not in existing]
        skipped = len(queries) - len(pending)
        if skipped:
            print(f"Resuming: {skipped} queries already have traces, {len(pending)} remaining")
        queries = pending

    if not queries:
        print("All queries already have traces. Use --no-resume to re-run.")
        return

    print("Loading retriever (may take ~10s for the embedding model)…")
    retriever = HybridRetriever()
    retriever.load()
    print("Retriever ready.")

    errors = 0
    for i, query in enumerate(queries, 1):
        print(f"[{i}/{len(queries)}] {query.query_id}: {query.text[:60]}…")
        trace = run_query(query, retriever, system_version=args.version, k=args.k)
        path  = save_trace(trace)

        if trace.error:
            # Show the first line of the error — enough to diagnose billing/auth issues
            first_line = trace.error.splitlines()[0]
            print(f"  ERROR: {first_line}")
            errors += 1
        else:
            print(f"  ✓ {trace.output_tokens} output tokens, {trace.latency_ms:.0f}ms")

    print(f"\nDone. {len(queries) - errors} succeeded, {errors} errors.")
    print(f"Traces written to {TRACES_DIR}/")


if __name__ == "__main__":
    main()
