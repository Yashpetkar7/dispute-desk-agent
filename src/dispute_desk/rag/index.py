"""Build and load the clause index: a JSONL clause store, BM25, and optionally Chroma + BGE-M3.

BM25 always works (pure Python, good for exact clause numbers and terms like
"5.1.1.46"). Dense search is added when `pip install -e .[dense]` has been run
and the BGE-M3 model can be downloaded; the two are fused with reciprocal rank
fusion in search.py.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Protocol

from ..config import BANK_CORPUS_DIR, INDEX_DIR
from .fetch import raw_path
from .parse import Clause, parse_source
from .sources import ALL_SOURCES, BANK_SOURCES, PUBLIC_SOURCES
from .text import tokenize

CLAUSES_FILE = "clauses.jsonl"
CHROMA_DIR = "chroma"
COLLECTION = "dispute_desk_clauses"
DEFAULT_MODEL = "BAAI/bge-m3"


class Embedder(Protocol):
    name: str

    def encode(self, texts: list[str]) -> list[list[float]]: ...


class SentenceTransformerEmbedder:
    """BGE-M3 (multilingual, 1024-d) via sentence-transformers. About 2.3 GB on first download."""

    def __init__(self, model_name: str = DEFAULT_MODEL, device: str | None = None):
        from sentence_transformers import SentenceTransformer

        self.name = model_name
        self.model = SentenceTransformer(model_name, device=device)

    def encode(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True, batch_size=16,
                                 show_progress_bar=len(texts) > 64).tolist()


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = docs
        self.lens = [len(d) for d in docs]
        self.avgdl = (sum(self.lens) / len(docs)) if docs else 0.0
        self.tfs = [Counter(d) for d in docs]
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        out = []
        for tf, dl in zip(self.tfs, self.lens):
            s = 0.0
            for t in query:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1)))
            out.append(s)
        return out


def doc_text(c: Clause) -> str:
    """What gets indexed: clause id and heading help exact-reference queries."""
    return f"{c.clause_id} {c.heading} {c.text}"


def collect_clauses(include_public: bool = True, verbose: bool = True) -> list[Clause]:
    clauses: list[Clause] = []
    for src in BANK_SOURCES:
        clauses += parse_source(src, BANK_CORPUS_DIR / src.local_file)
    if include_public:
        for src in PUBLIC_SOURCES:
            path = raw_path(src)
            if not path.exists():
                if verbose:
                    print(f"skip {src.source_id}: {path} not found (run `dispute-desk fetch`)")
                continue
            try:
                got = parse_source(src, path)
            except Exception as e:
                print(f"FAIL {src.source_id}: {e}")
                continue
            mode = "fallback chunks (profile found no clauses)" if got and got[0].parse_mode == "fallback" else "clauses"
            if verbose:
                print(f"{src.source_id}: {len(got)} {mode}")
            clauses += got
    seen: dict[str, int] = {}
    for c in clauses:  # make chunk ids unique (a clause number can repeat in a long book)
        n = seen.get(c.chunk_id, 0)
        seen[c.chunk_id] = n + 1
        if n:
            c.clause_id = f"{c.clause_id} [{n + 1}]"
    return clauses


def build_index(index_dir: Path = INDEX_DIR, include_public: bool = True, dense: bool | str = "auto",
                embedder: Embedder | None = None, verbose: bool = True) -> dict:
    index_dir.mkdir(parents=True, exist_ok=True)
    clauses = collect_clauses(include_public, verbose)
    with (index_dir / CLAUSES_FILE).open("w", encoding="utf-8") as f:
        for c in clauses:
            f.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")
    info = {"clauses": len(clauses), "dense": False,
            "by_source": dict(Counter(c.source_id for c in clauses))}
    if dense:
        try:
            emb = embedder or SentenceTransformerEmbedder()
            _build_chroma(index_dir, clauses, emb)
            info["dense"], info["embedder"] = True, emb.name
        except ImportError as e:
            if dense is True:
                raise
            info["dense_skipped"] = f"{e.name or e} not installed; run pip install -e .[dense]"
        except Exception as e:
            if dense is True:
                raise
            info["dense_skipped"] = f"{type(e).__name__}: {e}"
    (index_dir / "index_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return info


def _build_chroma(index_dir: Path, clauses: list[Clause], emb: Embedder) -> None:
    import chromadb

    client = chromadb.PersistentClient(path=str(index_dir / CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass
    col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine", "embedder": emb.name})
    for i in range(0, len(clauses), 64):
        batch = clauses[i:i + 64]
        col.add(ids=[c.chunk_id for c in batch],
                embeddings=emb.encode([doc_text(c) for c in batch]),
                metadatas=[{"source_id": c.source_id, "language": c.language} for c in batch],
                documents=[c.text for c in batch])


def load_clauses(index_dir: Path = INDEX_DIR) -> list[Clause]:
    path = index_dir / CLAUSES_FILE
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run `dispute-desk ingest` first")
    with path.open(encoding="utf-8") as f:
        return [Clause.from_dict(json.loads(l)) for l in f if l.strip()]


def source_title(source_id: str) -> str:
    return ALL_SOURCES[source_id].title if source_id in ALL_SOURCES else source_id
