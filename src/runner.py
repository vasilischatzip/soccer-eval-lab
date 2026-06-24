"""
runner.py

End-to-end pipeline: Query → retrieve → generate → RAGTrace JSON.

Usage:
    python scripts/02_generate_traces.py
    (which calls run_query() for each entry in data/queries.jsonl)

Each trace is written as one JSON file to data/traces/<trace_id>.json.
The trace carries everything needed for Phase 2 error analysis:
  - the query and its category
  - all retrieved passages with their individual BM25/dense/RRF scores
  - the exact prompt sent to Claude
  - Claude's response
  - latency and token counts
  - system_version so v0 and v2 traces coexist cleanly

Why one file per trace (not one JSONL for all)?
  Opening a specific trace to read during error analysis is faster
  when each is its own file. The eval runner reads them all into memory
  anyway, so the format doesn't affect downstream processing.
"""

import json
import traceback
from datetime import datetime, timezone
from pathlib import Path

from src.rag.generator import generate, MODEL
from src.rag.retriever import HybridRetriever
from src.schemas import Query, RAGTrace

REPO_ROOT   = Path(__file__).parent.parent
TRACES_DIR  = REPO_ROOT / "data" / "traces"
TRACES_DIR.mkdir(parents=True, exist_ok=True)

RETRIEVAL_K      = 5
SYSTEM_VERSION   = "v0"


def run_query(
    query: Query,
    retriever: HybridRetriever,
    system_version: str = SYSTEM_VERSION,
    k: int = RETRIEVAL_K,
) -> RAGTrace:
    """Run one query through the full pipeline and return a RAGTrace."""
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    trace_id  = f"{query.query_id}_{system_version}_{timestamp}"

    try:
        passages = retriever.retrieve(query.text, k=k)
        prompt_text, response_text, input_tok, output_tok, latency = generate(
            query.text, passages
        )
        return RAGTrace(
            trace_id           = trace_id,
            query_id           = query.query_id,
            query_text         = query.text,
            system_version     = system_version,
            timestamp          = timestamp,
            retrieved_passages = passages,
            retrieval_k        = k,
            prompt_text        = prompt_text,
            response_text      = response_text,
            model              = MODEL,
            input_tokens       = input_tok,
            output_tokens      = output_tok,
            latency_ms         = latency,
        )

    except Exception as exc:
        return RAGTrace(
            trace_id           = trace_id,
            query_id           = query.query_id,
            query_text         = query.text,
            system_version     = system_version,
            timestamp          = timestamp,
            retrieved_passages = [],
            retrieval_k        = k,
            prompt_text        = "",
            response_text      = "",
            model              = MODEL,
            input_tokens       = 0,
            output_tokens      = 0,
            latency_ms         = 0.0,
            error              = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )


def save_trace(trace: RAGTrace) -> Path:
    out_path = TRACES_DIR / f"{trace.trace_id}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(trace.model_dump_json(indent=2))
    return out_path


def load_queries(path: Path | None = None) -> list[Query]:
    if path is None:
        path = REPO_ROOT / "data" / "queries.jsonl"
    queries = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                queries.append(Query.model_validate_json(line))
    return queries
