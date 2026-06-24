"""
Generate StatsBomb prose chunks for every match in the corpus.

Reads:
    data/corpus/statsbomb/matches/2_44.json   — index of all 38 PL matches
    data/corpus/statsbomb/events/{id}.json    — per-match events
    data/corpus/statsbomb/lineups/{id}.json   — per-match lineups

Writes:
    data/corpus/chunks_statsbomb.jsonl        — one JSON object per typed chunk

Expected output: 38 matches × 6 chunk types = 228 chunks.

This is intermediate output for source-specific summarisation.
Phase 1 final unified chunks.jsonl is built by a later script that merges
StatsBomb, Wikipedia, BBC, and Guardian.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

# Make src/ importable regardless of where we're invoked from
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from corpus.statsbomb_summarise import load_matches_index, summarise_match  # noqa: E402


def main() -> None:
    corpus_root = ROOT / "data" / "corpus" / "statsbomb"
    matches_path = corpus_root / "matches" / "2_44.json"
    events_dir = corpus_root / "events"
    lineups_dir = corpus_root / "lineups"
    out_path = ROOT / "data" / "corpus" / "chunks_statsbomb.jsonl"

    matches = load_matches_index(matches_path)
    print(f"Loaded {len(matches)} matches from {matches_path.relative_to(ROOT)}")

    counts: Counter = Counter()
    word_counts: list[int] = []
    failures: list[tuple[str, str]] = []

    with out_path.open("w", encoding="utf-8") as out_f:
        for match_id, match_meta in matches.items():
            events_path = events_dir / f"{match_id}.json"
            lineups_path = lineups_dir / f"{match_id}.json"

            if not events_path.exists() or not lineups_path.exists():
                failures.append((match_id, f"missing events or lineups file"))
                continue

            try:
                chunks = summarise_match(
                    match_id=match_id,
                    events_path=events_path,
                    lineups_path=lineups_path,
                    match_meta=match_meta,
                )
            except Exception as exc:  # noqa: BLE001
                failures.append((match_id, f"{type(exc).__name__}: {exc}"))
                continue

            for ch in chunks:
                out_f.write(json.dumps(ch.to_dict(), ensure_ascii=False) + "\n")
                counts[ch.meta["chunk_type"]] += 1
                word_counts.append(len(ch.text.split()))

    print(f"\nWrote {sum(counts.values())} chunks to {out_path.relative_to(ROOT)}")
    print("\nPer-type counts:")
    for chunk_type, n in sorted(counts.items()):
        print(f"  {n:>4}  {chunk_type}")

    if word_counts:
        word_counts.sort()
        print(f"\nWord-count distribution across all chunks:")
        print(f"  min     {word_counts[0]}")
        print(f"  p25     {word_counts[len(word_counts) // 4]}")
        print(f"  median  {word_counts[len(word_counts) // 2]}")
        print(f"  p75     {word_counts[3 * len(word_counts) // 4]}")
        print(f"  max     {word_counts[-1]}")
        print(f"  mean    {sum(word_counts) / len(word_counts):.0f}")

    if failures:
        print(f"\nFailures ({len(failures)}):")
        for match_id, reason in failures:
            print(f"  {match_id}: {reason}")
    else:
        print("\nAll matches processed without error.")


if __name__ == "__main__":
    main()
