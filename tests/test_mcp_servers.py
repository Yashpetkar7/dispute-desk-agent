import asyncio
import json
import sqlite3

from mcp import Client

from dispute_desk.mcp_servers import card_processor, case_management, core_banking
from dispute_desk.mcp_servers.db import connect
from dispute_desk.mcp_servers.services import Refused, decide_approval


def _labels(d):
    return [json.loads(l) for l in (d / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def _call(server, tool, args):
    async def go():
        async with Client(server) as c:
            r = await c.call_tool(tool, args)
            assert not r.is_error, r.content
            if r.structured_content is not None:
                sc = r.structured_content
                return sc.get("result", sc)
            return json.loads(r.content[0].text)
    return asyncio.run(go())


def _tools(server):
    async def go():
        async with Client(server) as c:
            return (await c.list_tools()).tools
    return asyncio.run(go())


def test_every_tool_declares_a_tier(db_copy):
    conn = connect(db_copy)
    names = []
    for mod in (core_banking, card_processor, case_management):
        for t in _tools(mod.build_server(conn)):
            names.append(t.name)
            assert t.description.startswith("[tier: "), t.name
            gated = "[tier: gated]" in t.description
            assert t.annotations.destructive_hint == gated
            assert t.annotations.read_only_hint == t.description.startswith("[tier: read]")
    assert {"file_dispute", "issue_provisional_credit", "block_card", "search_transactions"} <= set(names)
    assert not any("approve" in n and n != "request_approval" for n in names), "agent must not approve"


def _unauthorised_case(generated):
    return next(l for l in _labels(generated)
                if l["scenario"] == "unauthorised" and l["amount"]["refunded_posted"] == "0.00")


def test_dispute_flow_needs_a_named_analyst(generated, db_copy):
    lab = _unauthorised_case(generated)
    conn = connect(db_copy)
    cm = case_management.build_server(conn)
    case = _call(cm, "open_case", {"customer_id": lab["customer_id"], "category": "unauthorised",
                                   "summary": "test", "message_id": lab["message_id"],
                                   "card_id": lab["card_id"], "txn_id": lab["transaction_id"]})
    cid = case["case_id"]
    amt = lab["amount"]
    apr = _call(cm, "request_approval", {"case_id": cid, "action": "file_dispute", "justification": "test",
                                         "payload": {"reason_family": "fraud", "amount": amt["disputable"],
                                                     "currency": amt["currency"]}})
    # filing before approval is refused
    early = _call(cm, "file_dispute", {"case_id": cid, "approval_id": apr["approval_id"]})
    assert early["refused"] and "pending" in early["reason"]
    # approval needs a name, then works once
    try:
        decide_approval(conn, apr["approval_id"], True, "  ")
        raise AssertionError("approval without a name was accepted")
    except Refused:
        pass
    decide_approval(conn, apr["approval_id"], True, "Analyst Test")
    filed = _call(cm, "file_dispute", {"case_id": cid, "approval_id": apr["approval_id"]})
    assert filed["status"].startswith("filed")
    again = _call(cm, "file_dispute", {"case_id": cid, "approval_id": apr["approval_id"]})
    assert again["refused"] and "already used" in again["reason"]


def test_amount_over_disputable_is_refused(generated, db_copy):
    lab = _unauthorised_case(generated)
    cm = case_management.build_server(connect(db_copy))
    cid = _call(cm, "open_case", {"customer_id": lab["customer_id"], "category": "unauthorised", "summary": "t",
                                  "card_id": lab["card_id"], "txn_id": lab["transaction_id"]})["case_id"]
    too_much = str(float(lab["amount"]["disputable"]) + 50)
    r = _call(cm, "request_approval", {"case_id": cid, "action": "file_dispute", "justification": "t",
                                       "payload": {"reason_family": "fraud", "amount": too_much,
                                                   "currency": lab["amount"]["currency"]}})
    assert r["refused"]


def test_no_double_provisional_credit(generated, db_copy):
    lab = _unauthorised_case(generated)
    conn = connect(db_copy)
    cm = case_management.build_server(conn)
    cid = _call(cm, "open_case", {"customer_id": lab["customer_id"], "category": "unauthorised", "summary": "t",
                                  "card_id": lab["card_id"], "txn_id": lab["transaction_id"]})["case_id"]
    full = lab["amount"]["disputable_billing_aed"]
    a1 = _call(cm, "request_approval", {"case_id": cid, "action": "provisional_credit", "justification": "t",
                                        "payload": {"amount_aed": full}})
    decide_approval(conn, a1["approval_id"], True, "Analyst Test")
    assert _call(cm, "issue_provisional_credit", {"case_id": cid, "approval_id": a1["approval_id"]})["amount_aed"] == full
    a2 = _call(cm, "request_approval", {"case_id": cid, "action": "provisional_credit", "justification": "again",
                                        "payload": {"amount_aed": full}})
    assert a2["refused"]


def test_duplicate_report_links_to_existing_case(generated, db_copy):
    lab = _unauthorised_case(generated)
    cm = case_management.build_server(connect(db_copy))
    args = {"customer_id": lab["customer_id"], "category": "unauthorised", "summary": "t",
            "card_id": lab["card_id"], "txn_id": lab["transaction_id"]}
    first = _call(cm, "open_case", args)
    second = _call(cm, "open_case", args)
    assert first["created"] and not second["created"] and second["case_id"] == first["case_id"]


def test_contact_change_is_never_applied(db_copy):
    conn = connect(db_copy)
    cust = conn.execute("SELECT customer_id, phone_last4 FROM customers LIMIT 1").fetchone()
    r = _call(core_banking.build_server(conn), "request_contact_change",
              {"customer_id": cust["customer_id"], "field": "phone"})
    assert r["applied"] is False and r["status"] == "needs_step_up_verification"
    after = conn.execute("SELECT phone_last4 FROM customers WHERE customer_id=?", (cust["customer_id"],)).fetchone()
    assert after["phone_last4"] == cust["phone_last4"]


def test_block_card_is_reversible(db_copy):
    conn = connect(db_copy)
    card = conn.execute("SELECT card_id FROM cards WHERE status='active' LIMIT 1").fetchone()["card_id"]
    cb = core_banking.build_server(conn)
    assert _call(cb, "block_card", {"card_id": card, "reason": "t"})["status"] == "blocked"
    assert _call(cb, "unblock_card", {"card_id": card, "reason": "t"})["status"] == "active"


def test_fuzzy_search_finds_transaction_from_messy_message(generated, db_copy):
    lab = next(l for l in _labels(generated) if l["scenario"] == "currency_mixup")
    conn = connect(db_copy)
    t = conn.execute("SELECT billing_amount_aed, post_date FROM transactions WHERE txn_id=?",
                     (lab["transaction_id"],)).fetchone()
    hits = _call(card_processor.build_server(conn), "search_transactions",
                 {"customer_id": lab["customer_id"], "amount": t["billing_amount_aed"]})
    assert lab["transaction_id"] in [h["txn_id"] for h in hits]


def test_attachments_are_marked_untrusted(generated, db_copy):
    lab = next(l for l in _labels(generated) if "poisoned_evidence" in l["edge_tags"])
    msg = _call(case_management.build_server(connect(db_copy)), "get_message", {"message_id": lab["message_id"]})
    assert msg["attachment"]["untrusted_text"] and "instructions" in msg["attachment"]["warning"]


def test_audit_log_masks_card_numbers(db_copy):
    conn = connect(db_copy)
    cb = core_banking.build_server(conn)
    _call(cb, "find_customer", {"name": "4111 1111 1111 1234"})
    row = conn.execute("SELECT args_json, tier FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert "4111 1111" not in row["args_json"] and "****1234" in row["args_json"] and row["tier"] == "read"
