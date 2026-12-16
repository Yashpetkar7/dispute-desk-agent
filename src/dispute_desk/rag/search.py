"""Hybrid clause search with citations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..config import INDEX_DIR
from .index import BM25, CHROMA_DIR, COLLECTION, Embedder, SentenceTransformerEmbedder, doc_text, load_clauses
from .parse import Clause
from .text import tokenize

RRF_K = 60


@dataclass
class Hit:
    clause: Clause
    score: float
    bm25_rank: int | None
    dense_rank: int | None
    query_coverage: float

    @property
    def citation(self) -> str:
        return self.clause.citation

    def to_dict(self) -> dict:
        return {"citation": self.citation, "chunk_id": self.clause.chunk_id, "score": round(self.score, 5),
                "bm25_rank": self.bm25_rank, "dense_rank": self.dense_rank,
                "query_coverage": round(self.query_coverage, 2), "heading": self.clause.heading,
                "text": self.clause.text, "url": self.clause.url, "language": self.clause.language}


@dataclass
class SearchResult:
    query: str
    hits: list[Hit]
    low_confidence: bool
    mode: str

    def to_dict(self) -> dict:
        return {"query": self.query, "mode": self.mode, "low_confidence": self.low_confidence,
                "hits": [h.to_dict() for h in self.hits]}


class ClauseSearcher:
    def __init__(self, index_dir: Path = INDEX_DIR, embedder: Embedder | None = None, dense: bool | str = "auto"):
        self.clauses = load_clauses(index_dir)
        self.by_id = {c.chunk_id: i for i, c in enumerate(self.clauses)}
        self.tokens = [tokenize(doc_text(c)) for c in self.clauses]
        self.bm25 = BM25(self.tokens)
        self.collection, self.embedder = None, None
        if dense and (index_dir / CHROMA_DIR).exists():
            try:
                import chromadb

                self.collection = chromadb.PersistentClient(path=str(index_dir / CHROMA_DIR)).get_collection(COLLECTION)
                self.embedder = embedder or SentenceTransformerEmbedder(self.collection.metadata.get("embedder"))
            except Exception:
                if dense is True:
                    raise
                self.collection = None

    @property
    def mode(self) -> str:
        return "hybrid" if self.collection is not None else "bm25"

    def search(self, query: str, k: int = 5, source_ids: list[str] | None = None,
               language: str | None = None, pool: int = 50) -> SearchResult:
        allowed = [i for i, c in enumerate(self.clauses)
                   if (not source_ids or c.source_id in source_ids) and (not language or c.language == language)]
        qtok = tokenize(query)
        scores = self.bm25.scores(qtok)
        bm25_order = sorted((i for i in allowed if scores[i] > 0), key=lambda i: -scores[i])[:pool]
        bm25_rank = {i: r for r, i in enumerate(bm25_order, start=1)}

        dense_rank: dict[int, int] = {}
        if self.collection is not None and self.embedder is not None:
            where = None
            conds = ([{"source_id": {"$in": source_ids}}] if source_ids else []) + \
                    ([{"language": language}] if language else [])
            if len(conds) == 1:
                where = conds[0]
            elif conds:
                where = {"$and": conds}
            res = self.collection.query(query_embeddings=self.embedder.encode([query]),
                                        n_results=min(pool, max(1, len(allowed))), where=where)
            for r, cid in enumerate(res["ids"][0], start=1):
                if cid in self.by_id:
                    dense_rank[self.by_id[cid]] = r

        fused: dict[int, float] = {}
        for ranks in (bm25_rank, dense_rank):
            for i, r in ranks.items():
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + r)
        order = sorted(fused, key=lambda i: -fused[i])[:k]
        qset = set(qtok)
        hits = [Hit(self.clauses[i], fused[i], bm25_rank.get(i), dense_rank.get(i),
                    (len(qset & set(self.tokens[i])) / len(qset)) if qset else 0.0) for i in order]
        # Heuristic only: the agent must still decline when no clause actually answers.
        low = not hits or max(h.query_coverage for h in hits[:3]) < 0.34
        return SearchResult(query, hits, low, self.mode)
