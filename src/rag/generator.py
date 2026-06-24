"""
rag/generator.py

Calls Claude (claude-sonnet-4-6) with the retrieved passages
and the user query. Returns the response text and token usage.

Prompt design philosophy for v0:
  The system prompt is intentionally minimal. We want the model to fail
  in interesting, *studyable* ways — hallucinations, over-confidence,
  missed citations. A heavily engineered prompt would suppress failures
  and make Phase 2 error analysis shallow.

  The only instruction we give the model is to cite the passages it uses.
  This is the minimum needed to make retrieval quality evaluable: if the
  model cites [Source 3] we can check whether [Source 3] actually supports
  the claim. Without that, every factual check requires reading all passages.

  In v2, the student will decide which failure mode to fix and change the
  prompt accordingly. That delta is the point.
"""

import os
import time
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from src.schemas import RetrievedPassage

load_dotenv(Path(__file__).parent.parent.parent / ".env")

MODEL = "claude-sonnet-4-6"

SYSTEM_PROMPT = """\
You are a football analyst answering questions about Arsenal's 2003-04 Premier League season.
You will be given a set of retrieved passages from match reports, Wikipedia articles, and event data.
Answer the question using only the information in the passages.
When you use information from a passage, cite it as [Source N] where N is the passage number.
If the passages do not contain enough information to answer the question, say so explicitly.
Do not invent facts, scores, player names, or dates that are not in the passages."""


def build_prompt(query: str, passages: list[RetrievedPassage]) -> str:
    """Format the retrieved passages and query into a single user message."""
    passage_block = "\n\n".join(
        f"[Source {p.rank}] ({p.source_type})\n{p.text}"
        for p in passages
    )
    return f"Passages:\n\n{passage_block}\n\nQuestion: {query}"


def generate(
    query: str,
    passages: list[RetrievedPassage],
    client: anthropic.Anthropic | None = None,
) -> tuple[str, str, int, int, float]:
    """
    Call Claude and return (prompt_text, response_text, input_tokens,
    output_tokens, latency_ms).

    Args:
        query:    the user's question
        passages: retrieved passages from the retriever
        client:   optional pre-built Anthropic client (useful for tests)

    Returns:
        prompt_text   — the exact text sent as the user message
        response_text — Claude's reply
        input_tokens  — tokens consumed by the prompt
        output_tokens — tokens in the response
        latency_ms    — wall-clock time for the API call
    """
    if client is None:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    prompt_text = build_prompt(query, passages)
    t0 = time.time()

    message = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt_text}],
    )

    latency_ms = (time.time() - t0) * 1000
    response_text = message.content[0].text
    input_tokens  = message.usage.input_tokens
    output_tokens = message.usage.output_tokens

    return prompt_text, response_text, input_tokens, output_tokens, latency_ms
