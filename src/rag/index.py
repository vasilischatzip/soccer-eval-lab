"""
rag/index.py

Builds and persists the BM25 and dense (embedding) indices over the
combined corpus chunks.

Why two indices?
  BM25 is lexical: it finds passages that share exact words with the query.
  Fast, deterministic, free to run, and great for proper nouns ("van Nistelrooy",
  "Old Trafford"). Its failure mode: misses synonyms and paraphrases.

  Dense retrieval is semantic: it encodes the query and every passage as
  384-dim vectors (via all-MiniLM-L6-v2, ~90MB, runs on CPU). Finds passages
  that mean the same thing even if they use different words. Its failure mode:
  football vocabulary is underrepresented in MiniLM's training data, so player
  names and tactical terms may get weak embeddings.

  Using both together (hybrid) gives two independent failure surfaces to study
  in Phase 2 error analysis, which is why Hamel's v0 recommendation is hybrid.

Persisted artefacts (data/index/):
  corpus.pkl    — the full list of chunk dicts in the order the BM25 index uses
  bm25.pkl      — the BM25Okapi object
  embeddings.npy — numpy array of shape (n_chunks, 384); row i = embedding of chunk i
"""

import json
import pickle
import time
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi

REPO_ROOT  = Path(__file__).parent.parent.parent
CORPUS_DIR = REPO_ROOT / "data" / "corpus"
INDEX_DIR  = REPO_ROOT / "data" / "index"
INDEX_DIR.mkdir(parents=True, exist_ok=True)

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# fastembed uses ONNX Runtime rather than PyTorch — same model weights,
# same 384-dim vectors, but ~30 MB download instead of ~500 MB.

CHUNK_FILES = [
    CORPUS_DIR / "chunks_statsbomb.jsonl",
    CORPUS_DIR / "chunks_wikipedia.jsonl",
    CORPUS_DIR / "chunks_reports.jsonl",
]


def load_corpus() -> list[dict]:
    """Load all chunk files into a single flat list."""
    corpus = []
    for path in CHUNK_FILES:
        if not path.exists():
            print(f"WARNING: {path.name} not found — skipping")
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    corpus.append(json.loads(line))
    return corpus


def tokenise(text: str) -> list[str]:
    """
    Minimal whitespace tokeniser for BM25.
    Lower-casing ensures 'Arsenal' and 'arsenal' match equally.
    Keeping punctuation attached (e.g. "van Nistelrooy's") is fine for BM25 —
    it's exact-match anyway.
    """
    return text.lower().split()


def build_bm25(corpus: list[dict]) -> BM25Okapi:
    tokenised = [tokenise(chunk["text"]) for chunk in corpus]
    return BM25Okapi(tokenised)


def build_embeddings(corpus: list[dict], model: TextEmbedding) -> np.ndarray:
    texts = [chunk["text"] for chunk in corpus]
    print(f"  Encoding {len(texts)} passages with {EMBEDDING_MODEL}…")
    t0 = time.time()
    # fastembed.embed() returns a generator of numpy arrays; stack into matrix
    vecs = list(model.embed(texts))
    embeddings = np.stack(vecs).astype(np.float32)
    # L2-normalise so dot product == cosine similarity
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    embeddings = embeddings / np.where(norms == 0, 1, norms)
    print(f"  Done in {time.time() - t0:.1f}s")
    return embeddings


def build_and_save():
    print("Loading corpus…")
    corpus = load_corpus()
    print(f"  {len(corpus)} chunks from {len(CHUNK_FILES)} files")

    print("Building BM25 index…")
    bm25 = build_bm25(corpus)

    print("Loading embedding model…")
    model = TextEmbedding(EMBEDDING_MODEL)  # downloads ONNX weights on first run

    print("Building dense index…")
    embeddings = build_embeddings(corpus, model)

    print("Saving to data/index/…")
    with open(INDEX_DIR / "corpus.pkl", "wb") as f:
        pickle.dump(corpus, f)
    with open(INDEX_DIR / "bm25.pkl", "wb") as f:
        pickle.dump(bm25, f)
    np.save(INDEX_DIR / "embeddings.npy", embeddings)

    print(f"Index built: {len(corpus)} chunks, embeddings shape {embeddings.shape}")


if __name__ == "__main__":
    build_and_save()
