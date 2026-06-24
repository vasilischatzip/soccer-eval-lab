"""
schemas.py

Pydantic contracts for every data structure in the pipeline.

These are the load-bearing types. Downstream eval cases, judge prompts,
and the trace viewer all depend on this shape being stable. Any change
here is a schema migration — log it in decisions.md.

Design notes:
- Query is the input to the system. It carries a category tag so Phase 2
  error analysis can slice failure modes by query type.
- RetrievedPassage captures which chunk was retrieved, from where, and
  its scores — so retrieval quality can be evaluated independently of
  generation quality.
- RAGTrace is the full end-to-end record for one query run. It carries
  the exact prompt text so any weird generation can be fully reproduced.
  It carries system_version so v0 and v2 traces can coexist in the same
  data/traces/ directory without confusion.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class QueryCategory(str, Enum):
    """
    Rough taxonomy for Phase 2 error analysis slicing.
    The student assigns these when writing queries.jsonl.
    """
    FACTUAL_RECALL   = "factual_recall"    # "Who scored in the Wolves match?"
    COMPARISON       = "comparison"        # "Compare the Man Utd and Chelsea matches"
    REASONING        = "reasoning"         # "Which match had the highest xG?"
    AMBIGUOUS        = "ambiguous"         # Query the system might misinterpret
    OUT_OF_CORPUS    = "out_of_corpus"     # Asks about a match not in the dataset


class Query(BaseModel):
    """One query specimen, as written in data/queries.jsonl."""
    query_id: str = Field(description="Unique identifier, e.g. 'q001'")
    text: str     = Field(description="The question as a user would type it")
    category: QueryCategory = Field(
        description="Query type — used to slice failure modes in Phase 2"
    )
    notes: Optional[str] = Field(
        default=None,
        description="Student's optional note on intent or expected difficulty"
    )


class RetrievedPassage(BaseModel):
    """One passage returned by the retriever for a given query."""
    chunk_id: str     = Field(description="ID from the corpus chunk files")
    source_type: str  = Field(description="'statsbomb' | 'wikipedia' | 'bbc_report' | 'guardian_report'")
    match_id: Optional[str] = Field(
        default=None,
        description="StatsBomb match_id if this passage is tied to a specific match"
    )
    text: str         = Field(description="The passage text as fed into the prompt")
    bm25_score: Optional[float]  = Field(default=None)
    dense_score: Optional[float] = Field(default=None)
    rrf_score: float  = Field(description="Reciprocal rank fusion score; higher = more relevant")
    rank: int         = Field(description="1-indexed rank in the final retrieved set")


class RAGTrace(BaseModel):
    """
    Full end-to-end record for one query run.

    Every field here was chosen because it enables a specific eval:
    - retrieved_passages → retrieval quality eval (did we get the right chunks?)
    - prompt_text        → reproducibility; if the output is wrong, we can see why
    - response_text      → generation quality eval
    - latency_ms         → latency regression detection
    - input_tokens/output_tokens → cost tracking
    - system_version     → lets v0 and v2 coexist in data/traces/
    """
    trace_id: str         = Field(description="Unique, e.g. 'q001_v0_20240101T120000'")
    query_id: str         = Field(description="Links back to queries.jsonl")
    query_text: str       = Field(description="Copied from the Query for standalone readability")
    system_version: str   = Field(description="'v0', 'v1', 'v2' — the system that produced this trace")
    timestamp: str        = Field(description="ISO 8601 UTC timestamp of the run")

    retrieved_passages: list[RetrievedPassage] = Field(
        description="All passages fed to the generator, in rank order"
    )
    retrieval_k: int      = Field(description="Number of passages retrieved")

    prompt_text: str      = Field(
        description="The exact full prompt sent to the LLM, including system message and passages"
    )
    response_text: str    = Field(description="The model's raw text response")

    model: str            = Field(description="LLM model string, e.g. 'claude-sonnet-4-6'")
    input_tokens: int     = Field(description="Tokens in the prompt")
    output_tokens: int    = Field(description="Tokens in the response")
    latency_ms: float     = Field(description="Wall-clock time from request to first complete response")

    error: Optional[str] = Field(
        default=None,
        description="If the run failed, the error message. response_text will be empty."
    )
