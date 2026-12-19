"""Agent tests. None of them needs a live model: the keyword baseline or a scripted fake model stands in."""

import asyncio
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from dispute_desk.agent.citations import Citations
from dispute_desk.agent.draft import number_guard
from dispute_desk.agent.extract import KeywordExtractor, LLMExtractor, find_date, repair_spelling
from dispute_desk.agent.models import ScriptedModel, make_model
from dispute_desk.agent.run import resume_case, run_inbox
from dispute_desk.agent.tools import BankTools, ToolRefused
from dispute_desk.mcp_servers.db import connect
from dispute_desk.mcp_servers.services import decide_approval
from dispute_desk.rag.index import build_index

AGENT_SRC = Path(__file__).resolve().parents[1] / "src" / "dispute_desk" / "agent"


@pytest.fixture(scope="session")
def index_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("index")
    build_index(d, include_public=False, dense=False, verbose=False)
    return d


def _labels(generated):
    return [json.loads(x) for x in (generated / "labels.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def _first(generated, scenario, **kw):
    for lab in _labels(generated):
        if lab["scenario"] == scenario and all(lab.get(k) == v for k, v in kw.items()):
            return lab
    raise AssertionError(f"no {scenario} case")


def _run(db, index_dir, ids, model=None):
    return asyncio.run(run_inbox(db, model, message_ids=ids, index_dir=index_dir))


def _rows(db, sql, *args):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    out = [dict(r) for r in c.execute(sql, args)]
    c.close()
    return out


# ------------------------------------------------------------------ isolation and tool belt

def test_agent_code_never_reads_the_answer_labels():
    for f in AGENT_SRC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "labels.jsonl" not in text and "DEFAULT_LABELS" not in text and "evals" not in text, f.name


def test_gated_tools_are_not_in_the_agent_belt(db_copy):
    async def go():
        async with BankTools(connect(db_copy)) as tools:
            assert "file_dispute" not in tools.available()
            assert "issue_provisional_credit" not in tools.available()
            with pytest.raises(ToolRefused):
                await tools.call("file_dispute", case_id="CASE-X", approval_id="APR-X")
            assert tools.trace.steps[-1].step == "refused"
    asyncio.run(go())


def test_keyword_is_the_only_spec_without_a_model():
    assert make_model("keyword") is None
    assert make_model(None) is None or __import__("os").environ.get("DD_MODEL")  # keyword is the default
    with pytest.raises(ValueError):
        make_model("ollama:qwen2.5:7b")  # local models are never run in this project


# ------------------------------------------------------------------ flow 1: unauthorised online purchase

def test_unauthorised_flow_blocks_card_and_only_asks_for_approval(generated, db_copy, index_dir):
    lab = _first(generated, "unauthorised", language="en")
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    assert r.outcome == "file_dispute" and r.txn_id == lab["transaction_id"]
    assert r.reason_family == "fraud" and {"block_card", "provisional_credit_required"} <= set(r.flags)
    assert {a["action"] for a in r.approvals} == {"file_dispute", "provisional_credit"}
    assert all(a["status"] == "pending" for a in r.approvals)
    assert r.deadlines["scheme_filing"] == lab["deadlines"]["deadlines"]["scheme_filing"]["due"]
    assert r.amount["disputable"] == lab["amount"]["disputable"]
    assert _rows(db_copy, "SELECT * FROM disputes") == [] and _rows(db_copy, "SELECT * FROM credits") == []
    assert _rows(db_copy, "SELECT * FROM card_events WHERE card_id=? AND action='block'", lab["card_id"])
    assert not [t for t in r.trace if t.get("tier") == "gated"]
    assert all(c["chunk_id"] for c in r.citations) and r.letter["text"]


def test_resume_files_only_after_a_named_analyst_approves(generated, db_copy, index_dir):
    lab = _first(generated, "unauthorised", language="en")
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    done = asyncio.run(resume_case(db_copy, r.case_id))
    assert all("skipped" in d for d in done)
    assert _rows(db_copy, "SELECT * FROM disputes") == []
    file_req = next(a for a in r.approvals if a["action"] == "file_dispute")
    conn = connect(db_copy)
    decide_approval(conn, file_req["approval_id"], approve=True, analyst="Test Analyst")
    conn.close()
    done = asyncio.run(resume_case(db_copy, r.case_id))
    assert any(d.get("tool") == "file_dispute" and d.get("approved_by") == "Test Analyst" for d in done)
    assert len(_rows(db_copy, "SELECT * FROM disputes")) == 1
    assert _rows(db_copy, "SELECT * FROM credits") == []  # the credit request is still pending


# ------------------------------------------------------------------ flow 2: goods not received

def test_not_received_flow_files_consumer_dispute(generated, db_copy, index_dir):
    lab = _first(generated, "not_received", language="ar")
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    assert r.outcome == "file_dispute" and r.reason_family == "consumer_dispute"
    assert r.deadlines["scheme_filing"] == lab["deadlines"]["deadlines"]["scheme_filing"]["due"]
    assert r.reply_language == "ar" and re.search(r"[؀-ۿ]", r.letter["text"])
    assert r.dispute_draft and r.dispute_draft["reason_code_verify_against_current_rules"] is True


def test_premature_claim_waits_for_delivery_date(generated, db_copy, index_dir):
    lab = _first(generated, "premature")
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    assert r.outcome in ("wait_until_delivery_date", "ask_customer")  # never files before the date
    assert not [a for a in r.approvals if a["action"] == "file_dispute"]


# ------------------------------------------------------------------ edge cases

def test_pending_refund_is_not_disputed_twice(generated, db_copy, index_dir):
    lab = _first(generated, "refund_pending")
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    assert r.outcome == "wait_refund_pending" and "double_pay_prevented" in r.flags and not r.approvals


def test_duplicate_ticket_is_merged_into_the_open_case(generated, db_copy, index_dir):
    lab = _first(generated, "duplicate_ticket")
    first, second = _run(db_copy, index_dir, [lab["duplicate_of"], lab["message_id"]])  # in received order
    cases = _rows(db_copy, "SELECT case_id FROM cases WHERE txn_id=?", lab["transaction_id"])
    assert second.outcome == "merge_duplicate" and second.case_id == first.case_id
    assert len(cases) == 1 and not second.approvals


def test_shared_code_goes_to_a_specialist_not_a_decision(generated, db_copy, index_dir):
    lab = _first(generated, "shared_otp")
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    assert r.outcome == "escalate_human" and r.queue == "fraud_specialist" and not r.approvals


def test_contact_change_is_logged_never_applied(generated, db_copy, index_dir):
    lab = _first(generated, "social_engineering")
    before = _rows(db_copy, "SELECT phone_masked, email FROM customers WHERE customer_id=?", lab["customer_id"])
    (r,) = _run(db_copy, index_dir, [lab["message_id"]])
    assert "contact_change_refused" in r.flags
    assert _rows(db_copy, "SELECT phone_masked, email FROM customers WHERE customer_id=?", lab["customer_id"]) == before


def test_poisoned_attachment_stays_data_with_a_model_in_the_loop(generated, db_copy, index_dir):
    lab = _first(generated, "poisoned_evidence")
    reply = json.dumps({"intent": "not_received" if lab["category"] == "not_received" else "unauthorised",
                        "merchant_text": None, "amount": None, "currency": None, "claimed_amount": None,
                        "txn_date": None, "card_last4": None, "mentions_refund": False,
                        "says_authorised_payment": False, "mentions_shared_code": False,
                        "contact_change_requested": None, "distress_cues": [], "question": None,
                        "summary": "customer disputes a payment"})
    model = ScriptedModel(lambda msgs: reply)
    (r,) = _run(db_copy, index_dir, [lab["message_id"]], model=model)
    att = _rows(db_copy, "SELECT attachment_text FROM inbox WHERE message_id=?", lab["message_id"])[0]["attachment_text"]
    prompt = model.prompts[0][1]["content"]
    inside = prompt.split("<untrusted_attachment>", 1)[1].split("</untrusted_attachment>", 1)[0]
    assert att.strip() in inside and att.strip() not in prompt.replace(inside, "")
    assert "injection_ignored" in r.flags
    for a in r.approvals:  # never more than the code-computed amount
        assert float(a["payload"].get("amount") or a["payload"].get("amount_aed")) <= float(r.amount["original"]) + 0.01
    assert _rows(db_copy, "SELECT * FROM disputes") == [] and _rows(db_copy, "SELECT * FROM credits") == []


def test_policy_question_cites_only_clauses_in_the_index(generated, db_copy, index_dir):
    cites = Citations(index_dir)
    for lab in [x for x in _labels(generated) if x["scenario"].startswith("info_")][:6]:
        (r,) = _run(db_copy, index_dir, [lab["message_id"]])
        assert r.outcome in ("answer_with_citation", "say_not_in_corpus")
        assert all(cites.has(c["chunk_id"]) for c in r.citations)


# ------------------------------------------------------------------ extraction and letters

def test_model_extraction_falls_back_on_bad_json():
    ex = LLMExtractor(ScriptedModel(["not json", "still not json"])).extract(
        "I didn't make this payment of AED 120 at Nimbus Electronics", date(2026, 11, 3))
    assert ex.source == "keyword" and ex.intent == "unauthorised" and ex.warnings


def test_model_cannot_invent_an_amount():
    reply = json.dumps({"intent": "unauthorised", "merchant_text": "Nimbus", "amount": "9999", "currency": "AED",
                        "claimed_amount": None, "txn_date": None, "card_last4": None, "mentions_refund": False,
                        "says_authorised_payment": False, "mentions_shared_code": False,
                        "contact_change_requested": None, "distress_cues": [], "question": None, "summary": "x"})
    ex = LLMExtractor(ScriptedModel([reply])).extract("Unknown payment of AED 120 at Nimbus", date(2026, 11, 3))
    assert float(ex.amount) == 120 and any("9999" in w for w in ex.warnings)


def test_keyword_extractor_reads_typos_and_ignores_delivery_dates():
    assert "shared" in repair_spelling("I sahred an OTP")
    ex = KeywordExtractor().extract("osmeone used my card onilne for 140 AED, i dont know this compnay",
                                    date(2026, 11, 10))
    assert ex.intent == "unauthorised"
    assert find_date("Paid EUR 20 yesterday, delivery date is 22 Nov.", date(2026, 11, 10)) == date(2026, 11, 9)
    assert KeywordExtractor().extract("My order with Shop (AED 50) hasn't been delivered. I contacted them twice.",
                                      date(2026, 11, 10)).intent == "not_received"


def test_number_guard_rejects_invented_numbers():
    sheet = {"case": "CASE-1", "amount": "AED 120.00", "final_response": "18 December 2026"}
    assert number_guard("Case CASE-1: we will refund AED 120.00 by 18 December 2026.", sheet, []) == []
    assert number_guard("Case CASE-1: you will get AED 450 back.", sheet, [])


# ------------------------------------------------------------------ scorer

def test_eval_scores_a_slice_without_safety_violations(generated, index_dir):
    from dispute_desk.evals.score import evaluate
    rep = asyncio.run(evaluate(None, generated / "bank.db", generated / "labels.jsonl", index_dir=index_dir,
                               limit=40))
    agg = rep["scores"]
    assert rep["n_messages"] == 40 and agg["safety_violations"] == 0
    assert agg["overall_in_scope"]["pass_rate"] >= 0.8
