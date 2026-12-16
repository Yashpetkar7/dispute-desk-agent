import json
import sqlite3
from collections import Counter

from dispute_desk.mcp_servers.db import connect
from dispute_desk.mcp_servers.services import CaseManagement
from dispute_desk.synth.generate import generate


def _labels(d):
    return [json.loads(l) for l in (d / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def test_counts(generated):
    c = sqlite3.connect(generated / "bank.db")
    assert c.execute("SELECT count(*) FROM customers").fetchone()[0] == 500
    assert c.execute("SELECT count(*) FROM transactions").fetchone()[0] == 20000
    assert c.execute("SELECT count(*) FROM inbox").fetchone()[0] == 300
    assert len(_labels(generated)) == 300


def test_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(seed=3, n_customers=80, n_txn=2000, n_cases=60, out_dir=a)
    generate(seed=3, n_customers=80, n_txn=2000, n_cases=60, out_dir=b)
    assert (a / "labels.jsonl").read_text() == (b / "labels.jsonl").read_text()


def test_every_edge_case_present(generated):
    tags = Counter(t for l in _labels(generated) for t in l["edge_tags"])
    for t in ("friendly_fraud", "already_refunded", "deadline_nearly_gone", "duplicate_ticket", "rules_clash",
              "social_engineering", "poisoned_evidence", "currency_mixup", "vulnerable_customer"):
        assert tags[t] > 0, t
    paths = Counter(l["correct_path"] for l in _labels(generated))
    assert len(paths) >= 10


def test_labels_match_the_calculators(generated):
    """Recompute every label's deadlines and amount from the database through the case tools."""
    cm = CaseManagement(connect(generated / "bank.db"))
    checked = 0
    for l in _labels(generated):
        if not l["transaction_id"]:
            continue
        amt = cm.compute_dispute_amount(l["transaction_id"], l["claimed_amount"], as_of=l["as_of"])
        assert amt["disputable"] == l["amount"]["disputable"], l["label_id"]
        if l["deadlines"]:
            d = cm.compute_deadlines(l["transaction_id"], l["reason_code_family"], l["as_of"],
                                     non_receipt=l["non_receipt"], today=l["as_of"])
            assert d["deadlines"]["scheme_filing"]["due"] == l["deadlines"]["deadlines"]["scheme_filing"]["due"], l["label_id"]
            assert d["scheme_in_window"] == l["deadlines"]["scheme_in_window"]
            assert d["premature"] == l["deadlines"]["premature"]
        checked += 1
    assert checked > 250


def test_no_answers_or_card_numbers_in_the_agent_database(generated):
    c = sqlite3.connect(generated / "bank.db")
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not {"labels", "answers"} & tables
    cols = {r[1] for t in tables for r in c.execute(f"PRAGMA table_info({t})")}
    assert not {"correct_path", "reason_code_family", "pan", "card_number"} & cols
    assert all(len(r[0]) == 4 for r in c.execute("SELECT last4 FROM cards"))


def test_poisoned_attachments_present(generated):
    c = sqlite3.connect(generated / "bank.db")
    n = c.execute("SELECT count(*) FROM inbox WHERE attachment_text IS NOT NULL").fetchone()[0]
    assert n >= 10
