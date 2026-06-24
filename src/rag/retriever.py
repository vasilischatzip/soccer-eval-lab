"""
rag/retriever.py

Hybrid retrieval: BM25 (lexical) + dense (semantic), combined via
Reciprocal Rank Fusion (RRF).

How RRF works:
  Each retriever ranks all n documents. For document d at rank r in
  retriever i, its contribution is 1 / (k + r), where k is a smoothing
  constant (typically 60). Sum these contributions across both retrievers
  to get a final score; higher = more relevant.

  Why RRF instead of learned weights?
  It requires no training data and no tuning. It is robust to differences
  in score scale between BM25 (token frequency-based) and cosine similarity
  (0–1). And it tends to outperform naive score averaging in practice.
  For a v0 system designed to fail in interesting ways, simple and
  transparent beats optimised and opaque.

The retriever is stateless: load once at startup, call retrieve() many times.
"""

import pickle
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi

from src.schemas import RetrievedPassage

REPO_ROOT  = Path(__file__).parent.parent.parent
INDEX_DIR  = REPO_ROOT / "data" / "index"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RRF_K = 60  # Standard RRF smoothing constant


class HybridRetriever:
    def __init__(self):
        self.corpus:     list[dict]  = []
        self.bm25:       BM25Okapi | None = None
        self.embeddings: np.ndarray | None = None
        self.model:      TextEmbedding | None = None
        self._loaded = False

    def load(self):
        """Load indices from disk. Call once before first retrieve()."""
        with open(INDEX_DIR / "corpus.pkl", "rb") as f:
            self.corpus = pickle.load(f)
        with open(INDEX_DIR / "bm25.pkl", "rb") as f:
            self.bm25 = pickle.load(f)
        self.embeddings = np.load(INDEX_DIR / "embeddings.npy")
        self.model = TextEmbedding(EMBEDDING_MODEL)
        self._loaded = True

    def retrieve(self, query: str, k: int = 5) -> list[RetrievedPassage]:
        """
        Return the top-k passages for a query, ranked by RRF.

        Args:
            query: the question text
            k: number of passages to return

        Returns:
            List of RetrievedPassage, sorted by rrf_score descending.
        """
        assert self._loaded, "Call load() before retrieve()"
        n = len(self.corpus)

        # --- BM25 ---
        tokens = query.lower().split()
        bm25_scores = self.bm25.get_scores(tokens)  # shape (n,)
        bm25_ranks  = np.argsort(-bm25_scores)       # indices sorted best→worst

        # --- Dense ---
        # fastembed.embed() returns a generator; take the first (and only) vector
        q_emb = np.array(next(iter(self.model.embed([query]))), dtype=np.float32)
        # Corpus embeddings are already L2-normalised (done at index build time),
        # so dot product == cosine similarity
        dense_scores = self.embeddings @ q_emb        # shape (n,), dot = cosine (normalised)
        dense_ranks  = np.argsort(-dense_scores)

        # --- RRF fusion ---
        rrf: dict[int, float] = {}
        for rank, idx in enumerate(bm25_ranks):
            rrf[idx] = rrf.get(idx, 0.0) + 1.0 / (RRF_K + rank + 1)
        for rank, idx in enumerate(dense_ranks):
            rrf[idx] = rrf.get(idx, 0.0) + 1.0 / (RRF_K + rank + 1)

        # Sort by RRF score and take top k
        top_indices = sorted(rrf, key=lambda i: rrf[i], reverse=True)[:k]

        passages = []
        for position, idx in enumerate(top_indices, start=1):
            chunk = self.corpus[idx]
            passages.append(RetrievedPassage(
                chunk_id    = chunk["chunk_id"],
                source_type = chunk["source_type"],
                match_id    = chunk.get("match_id"),
                text        = chunk["text"],
                bm25_score  = float(bm25_scores[idx]),
                dense_score = float(dense_scores[idx]),
                rrf_score   = rrf[idx],
                rank        = position,
            ))

        return passages
