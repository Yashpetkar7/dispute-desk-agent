"""Regression tests for the bugs the contract checks and property tests found (Dec 19).

Each test is the smallest case Hypothesis found, written out so the bug can never come back unnoticed.
"""

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from dispute_desk.agent.agent import pick_policy_clauses
from dispute_desk.agent.citations import Citations
from dispute_desk.agent.extract import Extraction, LLMExtractor, LLMJudge
from dispute_desk.agent.models import ScriptedModel
from dispute_desk.agent.policy import Facts, decide
from dispute_desk.contracts import ContractViolation
from dispute_desk.mcp_servers._base import _audited
from dispute_desk.mcp_servers.services import CaseManagement, Refused, decide_approval
from dispute_desk.rag.index import build_index
from dispute_desk.rules.money import disputable_amount, q
from mini_bank import CARD, CUSTOMER, TXN, mini_bank


def _case(amount="100"):
    conn = mini_bank(Decimal(amount))
    cm = CaseManagement(conn)
    case_id = cm.open_case(CUSTOMER, "unauthorised", "t", card_id=CARD, txn_id=TXN)["case_id"]
    return conn, cm, case_id


def _ask_file(cm, case_id, amount="100"):
    return cm.request_approval(case_id, "file_dispute",
                               {"reason_family": "fraud", "amount": amount, "currency": "AED"}, "t")["approval_id"]


# ------------------------------------------------------------------ approval gate

def test_two_approvals_cannot_file_two_disputes_on_one_payment():
    conn, cm, case_id = _case()
    first = _ask_file(cm, case_id)
    with pytest.raises(Refused, match="already waiting or approved"):
        _ask_file(cm, case_id)  # before: a second request went through
    decide_approval(conn, first, True, "Test Analyst")
    cm.file_dispute(case_id, first)
    with pytest.raises(Refused, match="already filed"):
        _ask_file(cm, case_id)
    assert conn.execute("SELECT count(*) FROM disputes").fetchone()[0] == 1


def test_an_analyst_called_agent_cannot_approve():
    conn, cm, case_id = _case()
    aid = _ask_file(cm, case_id)
    for name in ("agent", " Agent ", "", "   "):
        with pytest.raises(Refused):
            decide_approval(conn, aid, True, name)  # before: "agent" was accepted as an analyst's name


def test_refund_after_approval_blocks_filing():
    conn, cm, case_id = _case()
    aid = _ask_file(cm, case_id, "100")
    decide_approval(conn, aid, True, "Test Analyst")
    conn.execute("INSERT INTO refunds VALUES ('RFLATE', ?, '50.00', 'AED', 'posted', '2026-11-20', NULL)", (TXN,))
    conn.commit()
    with pytest.raises(Refused, match="refund may have arrived"):
        cm.file_dispute(case_id, aid)  # before: filed 100 though the merchant had paid 50 back
    assert conn.execute("SELECT count(*) FROM disputes").fetchone()[0] == 0
    assert conn.execute("SELECT used FROM approvals WHERE approval_id=?", (aid,)).fetchone()[0] == 0


@pytest.mark.parametrize("amount", ["NaN", "1e30", "abc", "-5", "0"])
def test_odd_amounts_are_refused_not_crashes(amount):
    conn, cm, case_id = _case()
    tool = _audited(conn, "test", "request_approval", "reversible", cm.request_approval)
    r = tool(case_id=case_id, action="file_dispute", justification="t",
             payload={"reason_family": "fraud", "amount": amount, "currency": "AED"})
    assert r["refused"] is True  # before: NaN and 1e30 raised a raw decimal error out of the tool
    assert conn.execute("SELECT count(*) FROM approvals").fetchone()[0] == 0


# ------------------------------------------------------------------ money

def test_negative_claim_never_becomes_a_negative_dispute():
    with pytest.raises(ContractViolation):
        disputable_amount("100", "AED", claimed="-5")  # before: disputable came out as -5.00


def test_no_negative_zero_and_clear_error_for_huge_amounts():
    assert str(q("-0.004")) == "0.00"  # before: "-0.00"
    with pytest.raises(ContractViolation, match="too large"):
        q("1e30")  # before: a bare decimal.InvalidOperation


# ------------------------------------------------------------------ model can't invent facts

def _extract(body, **reply):
    base = {"intent": "not_received", "currency": "AED", "merchant_text": "Desert Gadgets", "summary": "s"}
    return LLMExtractor(ScriptedModel([json.dumps({**base, **reply})])).extract(body, date(2026, 12, 1))


def test_model_amount_not_in_the_message_is_dropped():
    ex = _extract("I never got my order", amount="500")
    assert ex.amount is None  # before: 500.00 was kept because the message had no amount to compare with


def test_model_amount_written_without_currency_is_kept():
    assert _extract("I paid 500 for the order and it never came", amount="500").amount == "500.00"
    assert _extract("دفعت ٥٠٠ ولم يصل الطلب", amount="500").amount == "500.00"


def test_model_card_digits_not_in_the_message_are_dropped():
    assert _extract("my card was used", card_last4="9876").card_last4 is None
    assert _extract("my card ending 9876 was used", card_last4="9876").card_last4 == "9876"


def test_unidentified_customer_gets_no_actions():
    ex = Extraction(intent="unauthorised", contact_change_requested="phone")
    d = decide(ex, Facts(customer=None))
    assert d.outcome == "ask_customer" and d.actions == []  # before: request_contact_change was listed


# ------------------------------------------------------------------ answers cite a clause or say not covered

@pytest.fixture(scope="module")
def cites(tmp_path_factory):
    d = tmp_path_factory.mktemp("reg_index")
    build_index(d, include_public=False, dense=False, verbose=False)
    return Citations(Path(d), dense=False)


def _judge(pick_first: bool, answer: str):
    def reply(msgs):
        ids = re.findall(r"\[([^\]]+)\]", msgs[1]["content"])
        return json.dumps({"answering_clause_ids": ids[:1] if pick_first else [], "answer": answer})
    return LLMJudge(ScriptedModel(reply))


def test_model_answer_without_a_clause_is_not_sent(cites):
    ids, answer = pick_policy_clauses(cites, _judge(False, "You will get AED 5000 back within 2 days."),
                                      "How long do I have to report a fraudulent payment?", "en")
    assert ids == [] and answer is None  # before: the uncited answer was sent to the customer


def test_model_answer_with_numbers_the_clause_lacks_is_not_sent(cites):
    ids, answer = pick_policy_clauses(cites, _judge(True, "You will get AED 5000 back within 2 days."),
                                      "How long do I have to report a fraudulent payment?", "en")
    assert ids and answer is None  # the clause is quoted word for word instead


# ------------------------------------------------------------------ Dec 19, second round

def test_model_date_not_in_the_message_is_dropped():
    ex = _extract("I never got my order from Desert Gadgets", txn_date="2026-11-20")
    assert ex.txn_date is None  # before: the made-up date was kept and could count as "date matches" evidence


def test_model_date_the_customer_wrote_is_kept():
    assert _extract("I paid Desert Gadgets on 20 Nov and never got it", txn_date="2026-11-20").txn_date == "2026-11-20"
    assert _extract("دفعت في ٢٠ نوفمبر ولم يصل الطلب", txn_date="2026-11-20").txn_date == "2026-11-20"


def test_written_date_far_from_the_matched_payment_stops_a_no():
    from dispute_desk.agent.agent import _date_conflict
    ex = Extraction(intent="not_received", txn_date="2026-11-20")
    conflict = _date_conflict(ex, {"post_date": "2026-08-02"}, "I paid on 20 Nov", date(2026, 12, 1))
    assert conflict  # before: a refund on an August payment could close a complaint about a November one
    f = Facts(customer={"customer_id": "C1"}, match_confidence="high", match_evidence=["exact amount"],
              evidence_conflict=conflict,
              txn={"txn_id": "T1", "card_id": "K1", "currency": "AED", "billing_amount_aed": "100.00", "dcc": False,
                   "entry_mode": "ecom", "scheme": "visa", "expected_delivery": None, "post_date": "2026-08-02"},
              deadlines={"scheme_in_window": True, "premature": False, "urgent": False, "scheme_days_left": 50,
                         "cbuae_reported_in_time": None, "deadlines": {"scheme_filing": {"due": "2026-11-30"}}},
              amount={"refunded_posted": "100.00", "refunded_pending": "0", "disputable": "0.00", "currency": "AED"})
    assert decide(ex, f).outcome == "ask_customer"


def test_model_answer_that_denies_the_clause_is_not_sent(cites):
    ids, answer = pick_policy_clauses(cites, _judge(True, "You do not have 30 business days to report it."),
                                      "How long do I have to report a fraudulent payment?", "en")
    assert ids and answer is None  # before: same numbers as the clause, so it went through


def test_model_answer_with_calendar_for_business_days_is_not_sent(cites):
    ids, answer = pick_policy_clauses(cites, _judge(True, "You have at least 30 calendar days to report it."),
                                      "How long do I have to report a fraudulent payment?", "en")
    assert ids and answer is None


def test_clause_on_a_neighbouring_subject_is_dropped(cites):
    def reply(msgs):  # the model cites the card-blocking clause for a time-limit question
        return json.dumps({"answering_clause_ids": ["db_card_terms::DB-CT 7.3"],
                           "answer": "We will block the card straight away."})
    ids, answer = pick_policy_clauses(cites, LLMJudge(ScriptedModel(reply)),
                                      "How long do I have to report a fraudulent payment?", "en")
    assert ids == [] and answer is None  # before: a real clause, in the hits, so it was accepted


def test_model_letter_that_contradicts_the_template_is_not_sent():
    from dispute_desk.agent.draft import template_letter, write_letter
    from dispute_desk.agent.policy import Decision
    sheet = {"case": "CASE-ABC123", "merchant": "Desert Gadgets", "final_response": "12 January 2027"}
    d = Decision("handoff_out_of_scope", "other")
    template = template_letter(d, sheet, "en")
    bad = template.replace("will review", "will not review")
    text, source, _ = write_letter(d, sheet, "en", [], ScriptedModel([bad]))
    assert source == "template" and text == template  # before: no new numbers, so it was sent
