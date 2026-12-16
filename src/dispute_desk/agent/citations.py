"""Clause citations in English and Arabic, from the rules index only.

Every clause the agent quotes is looked up in the clause index. A clause that is
not in the index cannot be cited, so the agent cannot invent one. If `dispute-desk
ingest` has not been run yet, the bank's own policy (English and Arabic) is indexed
in memory so the agent still works.
"""

from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..config import INDEX_DIR
from ..rag.index import CLAUSES_FILE, build_index
from ..rag.search import ClauseSearcher
from .policy_search import PolicySearch

EN_SOURCE, AR_SOURCE = "db_card_terms", "db_card_terms_ar"


@dataclass
class Cited:
    chunk_id: str
    citation: str
    language: str
    text: str

    def to_dict(self) -> dict:
        return {"chunk_id": self.chunk_id, "citation": self.citation, "language": self.language,
                "text": self.text}


class Citations:
    def __init__(self, index_dir: Path | None = INDEX_DIR, dense: bool | str = "auto"):
        index_dir = index_dir or INDEX_DIR
        if not (Path(index_dir) / CLAUSES_FILE).exists():
            index_dir = Path(tempfile.mkdtemp(prefix="dd_index_"))
            build_index(index_dir, include_public=False, dense=False, verbose=False)
            dense = False
        self.searcher = ClauseSearcher(Path(index_dir), dense=dense)
        self.by_id = {c.chunk_id: c for c in self.searcher.clauses}
        self.policy = PolicySearch(self.searcher.clauses)

    def get(self, chunk_id: str) -> Cited:
        c = self.by_id.get(chunk_id)
        if c is None:
            raise KeyError(f"clause {chunk_id} is not in the index; it cannot be cited")
        return Cited(c.chunk_id, c.citation, c.language, c.text)

    def has(self, chunk_id: str) -> bool:
        return chunk_id in self.by_id

    def bank_terms(self, clause_no: str, language: str = "en") -> Cited:
        """Card terms clause by number (e.g. '7.2'), in Arabic when that version has it, else English."""
        if language == "ar":
            ar = f"{AR_SOURCE}::DB-CT-AR {clause_no}"
            if ar in self.by_id:
                return self.get(ar)
        return self.get(f"{EN_SOURCE}::DB-CT {clause_no}")

    def procedure(self, clause_no: str) -> Cited:
        return self.get(f"db_dispute_procedure::DB-DP {clause_no}")

    def vocabulary(self) -> set[str]:
        """Words used in the indexed clauses (English, 4+ letters), for the no-model judge."""
        vocab = {w for c in self.by_id.values() for w in re.findall(r"[a-z]{4,}", c.text.lower())}
        return vocab | {w.rstrip("s") for w in vocab}

    def policy_search(self, question: str, language: str = "en", k: int = 5) -> dict:
        """Search the customer-facing card terms for a customer's policy question."""
        return self.policy.search(question, language=language, k=k)

    def search(self, query: str, language: str | None = None, k: int = 5) -> dict:
        res = self.searcher.search(query, k=k, language=language)
        return res.to_dict()
