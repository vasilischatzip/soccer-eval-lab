"""
scripts/search_corpus.py

A targeted corpus lookup for error analysis. It answers exactly ONE question:
"Is fact X actually in the corpus, or did retrieval just miss it?"

This does NOT do your open coding for you. It exists so that when a trace makes
you wonder "the model said it couldn't find the scoreline — but IS the scoreline
in my data?", you can check in one command instead of reading 1,570 chunks by
hand. That single check is what separates a *retrieval failure* code from a
*corpus limitation* code — and they get fixed in completely different ways.

You do NOT run this on every trace. Most failure modes (hallucinations,
citation mismatches, wrong tense, internal contradictions) are visible from the
trace alone — read the full retrieved passages in the trace JSON. Reach for this
ONLY when the question is "retrieval miss vs. genuine corpus gap?".

Usage:
    python scripts/search_corpus.py "5-1"                 # one term
    python scripts/search_corpus.py Arsenal Everton       # ALL terms must appear
    python scripts/search_corpus.py --source wikipedia "4-1"
    python scripts/search_corpus.py --regex "[4-9][-][0-3]"   # margin >= ... etc.

Notes:
    - Matching is case-insensitive.
    - Dashes are normalised: "5-1", "5–1" (en) and "5—1" (em) all match each
      other, so you don't get burned by typography (the exact thing that hid
      the 4–2 in q001).
"""

import argparse
import glob
import json
import re
from pathlib import Path

CORPUS_GLOB = Path(__file__).parent.parent / "data" / "corpus" / "chunks_*.jsonl"


def norm(s: str) -> str:
    """Lowercase and flatten every kind of dash to a plain hyphen."""
    return re.sub(r"[–—]", "-", s.lower())


def main() -> None:
    ap = argparse.ArgumentParser(description="Search the chunked corpus.")
    ap.add_argument("terms", nargs="+", help="term(s) to find; ALL must appear")
    ap.add_argument("--source", help="limit to a source_type, e.g. wikipedia / bbc_report / statsbomb")
    ap.add_argument("--regex", action="store_true", help="treat the single term as a regex")
    ap.add_argument("--limit", type=int, default=25, help="max hits to print")
    args = ap.parse_args()

    hits = 0
    for f in sorted(glob.glob(str(CORPUS_GLOB))):
        for line in open(f, encoding="utf-8"):
            chunk = json.loads(line)
            if args.source and chunk.get("source_type") != args.source:
                continue
            text = chunk.get("text", "")
            hay = norm(text)

            if args.regex:
                m = re.search(args.terms[0], hay)
                matched = bool(m)
            else:
                matched = all(norm(t) in hay for t in args.terms)

            if not matched:
                continue

            hits += 1
            if hits > args.limit:
                continue

            meta = chunk.get("meta", {}) or {}
            tag = meta.get("chunk_type", "")
            date = meta.get("date", "")
            # show a snippet centred on the first matched term
            anchor = norm(args.terms[0]) if not args.regex else None
            pos = hay.find(anchor) if anchor and anchor in hay else 0
            start = max(0, pos - 60)
            snippet = text[start:start + 160].replace("\n", " ").strip()
            print(f"[{chunk.get('source_type'):<11}] {chunk.get('chunk_id')}  ({tag} {date})")
            print(f"    …{snippet}…\n")

    print(f"— {hits} chunk(s) matched" + (f"; showed first {args.limit}" if hits > args.limit else ""))


if __name__ == "__main__":
    main()
