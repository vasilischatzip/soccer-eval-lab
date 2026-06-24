"""
build_index.py

CLI wrapper around src/rag/index.py.

Run this once after all chunk files are in place, and again whenever
the corpus changes (e.g. after adding Guardian articles).

Usage:
    python scripts/build_index.py

Output:
    data/index/corpus.pkl      — ordered list of all chunk dicts
    data/index/bm25.pkl        — BM25Okapi index
    data/index/embeddings.npy  — dense vectors, one row per chunk
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.rag.index import build_and_save

if __name__ == "__main__":
    build_and_save()
