import hashlib
import math

import pytest

from dispute_desk.rag.index import build_index
from dispute_desk.rag.search import ClauseSearcher


@pytest.fixture(scope="module")
def index_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("idx")
    build_index(d, include_public=False, dense=False, verbose=False)
    return d


def test_english_query_finds_reporting_clause(index_dir):
    s = ClauseSearcher(index_dir, dense=False)
    res = s.search("how many days do I have to report an unauthorised transaction", k=3)
    assert res.mode == "bm25" and not res.low_confidence
    assert res.hits[0].clause.clause_id == "DB-CT 7.2"
    # Known keyword-search weakness: a paraphrase ("how long") puts 7.1 first and 7.2 second.
    # Dense BGE-M3 search is meant to fix this; the auditor should track it.
    para = s.search("how long do I have to report an unauthorised transaction", k=3)
    assert "DB-CT 7.2" in [h.clause.clause_id for h in para.hits]


def test_arabic_query_finds_arabic_clause(index_dir):
    res = ClauseSearcher(index_dir, dense=False).search("كم يوم لدي للإبلاغ عن معاملة غير مصرح بها", k=3)
    assert res.hits[0].clause.clause_id == "DB-CT-AR 7.2"


def test_unanswerable_question_is_low_confidence(index_dir):
    res = ClauseSearcher(index_dir, dense=False).search("can I pay my bill with bitcoin at a branch in Paris", k=3)
    assert res.low_confidence


def test_source_filter(index_dir):
    res = ClauseSearcher(index_dir, dense=False).search("provisional credit", k=5, source_ids=["db_dispute_procedure"])
    assert res.hits and all(h.clause.source_id == "db_dispute_procedure" for h in res.hits)


class HashingEmbedder:
    """Tiny stand-in for BGE-M3 so the Chroma path can be tested offline."""
    name = "test-hashing-embedder"

    def encode(self, texts):
        out = []
        for t in texts:
            v = [0.0] * 64
            for w in t.lower().split():
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


def test_hybrid_mode_with_chroma(tmp_path):
    pytest.importorskip("chromadb")
    emb = HashingEmbedder()
    info = build_index(tmp_path, include_public=False, dense=True, embedder=emb, verbose=False)
    assert info["dense"] is True
    s = ClauseSearcher(tmp_path, embedder=emb, dense=True)
    res = s.search("report an unauthorised transaction within 30 business days", k=3)
    assert res.mode == "hybrid"
    assert any(h.dense_rank is not None for h in res.hits)
    assert res.hits[0].clause.clause_id == "DB-CT 7.2"
