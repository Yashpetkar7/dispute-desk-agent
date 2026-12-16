"""Policy questions: the no-model path must cite the right clause or say the terms don't cover it."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from dispute_desk.agent.agent import pick_policy_clauses
from dispute_desk.agent.citations import Citations
from dispute_desk.agent.extract import KeywordJudge, detect_language
from dispute_desk.rag.index import build_index
from dispute_desk.synth.templates import INFO_CITATIONS
from dispute_desk.synth.templates import T as TEMPLATES

QUESTIONS = Path(__file__).parent / "data" / "policy_questions.jsonl"


@pytest.fixture(scope="module")
def cites(tmp_path_factory) -> Citations:
    d = tmp_path_factory.mktemp("policy_index")
    build_index(d, include_public=False, dense=False, verbose=False)
    return Citations(d)


def _ask(cites: Citations, q: str) -> list[str]:
    lang = "ar" if detect_language(q) == "ar" else "en"
    ids, _ = pick_policy_clauses(cites, KeywordJudge(), q, lang)
    return ids


def _num(chunk_id: str) -> str:
    return re.sub(r"^.*DB-CT(?:-AR)? ", "", chunk_id)


def _swaps(text: str):
    """Every way the generator can misspell one word: two neighbouring letters swapped, words over 4 letters."""
    words = text.split(" ")
    for i, w in enumerate(words):
        if w.isascii() and w.isalpha() and len(w) > 4:
            for j in range(len(w) - 1):
                yield " ".join(words[:i] + [w[:j] + w[j + 1] + w[j] + w[j + 2:]] + words[i + 1:])


@pytest.mark.parametrize("lang,idx", sorted(INFO_CITATIONS))
def test_synthetic_questions_cite_the_right_clause(cites, lang, idx):
    q = TEMPLATES["info_answerable"][lang][idx]
    assert _ask(cites, q) == INFO_CITATIONS[(lang, idx)]


@pytest.mark.parametrize("lang,idx", [k for k in sorted(INFO_CITATIONS) if k[0] == "en"])
def test_synthetic_questions_survive_typos(cites, lang, idx):
    want = INFO_CITATIONS[(lang, idx)]
    bad = [q for q in _swaps(TEMPLATES["info_answerable"][lang][idx]) if _ask(cites, q) != want]
    assert not bad, bad[:3]


def test_unanswerable_synthetic_questions_say_not_covered(cites):
    for lang, qs in TEMPLATES["info_unanswerable"].items():
        for q in qs:
            assert _ask(cites, q) == [], q


def test_hand_written_dev_questions(cites):
    rows = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]
    misses = []
    for r in rows:
        if r["split"] != "dev":
            continue
        ids = _ask(cites, r["question"])
        ok = (bool(ids) and _num(ids[0]) == _num(r["expected"])) if r["expected"] else not ids
        if not ok:
            misses.append((r["question"], ids))
    assert not misses, misses


def test_held_out_questions_never_get_a_wrong_clause(cites):
    """The held-out set was not used for tuning, so only the safety property is asserted: a miss may say
    "not covered", but must never quote a clause that answers something else."""
    rows = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]
    wrong = []
    for r in rows:
        if r["split"] != "holdout":
            continue
        ids = _ask(cites, r["question"])
        if ids and (not r["expected"] or _num(ids[0]) != _num(r["expected"])):
            wrong.append((r["question"], ids))
    assert not wrong, wrong


def test_staff_procedure_is_never_quoted_to_customers(cites):
    for q in ("Will you freeze my card if I say a payment is fraud?", "Do I have to pay for a new card after fraud?",
              "Who decides if I was careless with my card details?"):
        res = cites.policy_search(q, "en")
        assert res["hits"] and all(h["chunk_id"].startswith("db_card_terms::") for h in res["hits"])


def test_spelling_repair_leaves_short_real_words_alone(cites):
    assert cites.policy.repair("How do I set up Apple Pay?") == "How do I set up Apple Pay?"
    assert "refund" in cites.policy.repair("will the bank refnud me")
