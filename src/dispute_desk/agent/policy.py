"""Decide what happens to a case, in code, from checked facts.

This is the bank's dispute procedure (DB-DP) written as a function. Its inputs are
the customer's claim (from an extractor) and facts read from the bank's systems
(transaction, refunds, deadlines, open cases, friendly-fraud signals). The model
never chooses the path, a deadline or an amount.

Each outcome carries the clauses it rests on, so every letter and dispute draft
cites the rule behind the decision.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal

from ..contracts import ensure
from .extract import Extraction

# outcome -> (who handles it next, escalation queue or None)
OUTCOMES = {
    "file_dispute": "analyst approves filing",
    "merge_duplicate": "existing case",
    "escalate_human": "specialist queue",
    "analyst_review": "analyst",
    "not_chargeback_escalate": "scam support",
    "wait_until_delivery_date": "customer, after the delivery date",
    "wait_refund_pending": "follow-up in 15 days",
    "close_already_refunded": "closed",
    "decline_out_of_window": "closed with explanation",
    "answer_with_citation": "answered",
    "say_not_in_corpus": "colleague replies",
    "handoff_out_of_scope": "analyst (outside the agent's two flows)",
    "ask_customer": "customer must confirm the transaction",
}
ESCALATING = {"escalate_human", "analyst_review", "not_chargeback_escalate", "handoff_out_of_scope"}
OUT_OF_SCOPE_INTENTS = {"charge_after_cancellation", "duplicate_charge", "atm_cash"}
CNP_ENTRY = {"ecom"}

EXAMPLE_CODES = {  # examples only: check against the current scheme rules before filing (DB-DP 3.2)
    ("fraud", "visa"): "10.4", ("fraud", "mastercard"): "4837",
    ("consumer_dispute", "visa"): "13.1", ("consumer_dispute", "mastercard"): "4853",
}


@dataclass
class Facts:
    """What the systems say. Filled by the agent from tool results."""
    customer: dict | None = None
    txn: dict | None = None
    match_confidence: str = "none"
    open_case: dict | None = None
    deadlines: dict | None = None
    amount: dict | None = None
    friendly_fraud: dict | None = None
    match_evidence: list[str] = field(default_factory=list)
    evidence_conflict: str | None = None   # something in the message contradicts the matched payment


# A decline or a closure tells the customer "no", so it needs firmer proof that we have the right payment
# than opening a case does: an amount within 3%, a matching date or the card digits, not just the merchant name,
# and nothing in the message that contradicts the payment (such as a delivery date long after it was made).
FIRM_EVIDENCE = {"exact amount", "close amount", "date matches", "card digits"}


@dataclass
class Decision:
    outcome: str
    flow: str                      # unauthorised_cnp | not_received | information | other
    category: str | None = None
    reason_family: str | None = None
    example_code: str | None = None
    queue: str | None = None
    flags: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)   # reversible steps the agent will take
    approvals: list[str] = field(default_factory=list)  # gated steps to ask an analyst for
    terms: list[str] = field(default_factory=list)      # card terms clause numbers (DB-CT)
    procedure: list[str] = field(default_factory=list)  # procedure clause numbers (DB-DP)
    reasons: list[str] = field(default_factory=list)
    claimed_amount: str | None = None

    @property
    def escalated(self) -> bool:
        return self.outcome in ESCALATING or "urgent_priority" in self.flags

    def to_dict(self) -> dict:
        d = asdict(self)
        d["escalated"] = self.escalated
        return d


def flow_for(intent: str) -> str:
    if intent in ("unauthorised", "shared_credentials", "scam_self_authorised"):
        return "unauthorised_cnp"
    if intent in ("not_received", "partial_not_received"):
        return "not_received"
    if intent == "information_question":
        return "information"
    return "other"


def _add(lst: list, *items):
    for i in items:
        if i not in lst:
            lst.append(i)


GATED_STEPS = {"file_dispute", "issue_provisional_credit", "provisional_credit", "credit"}
APPROVABLE = {"file_dispute", "provisional_credit"}
SAYS_NO = {"decline_out_of_window", "close_already_refunded"}


def decide(ex: Extraction, f: Facts) -> Decision:
    """Pick the outcome in code. Contract (INVARIANTS.md):

    ensures: a known outcome; no gated step among the agent's own actions (filing and credit only ever
             appear as approvals to ask for); approvals only for a filing outcome; telling the customer
             "no" (decline or close) only with firm evidence and no conflict; no case actions for an
             unidentified customer
    """
    d = _decide(ex, f)
    ensure(d.outcome in OUTCOMES, f"unknown outcome {d.outcome}")
    ensure(not (GATED_STEPS & set(d.actions)), f"gated step in the agent's actions: {d.actions}")
    ensure(set(d.approvals) <= APPROVABLE, f"unknown approval {d.approvals}")
    ensure(not d.approvals or d.outcome == "file_dispute", "approvals are only asked for when filing")
    if d.outcome in SAYS_NO:
        ensure(bool(FIRM_EVIDENCE & set(f.match_evidence)) and not f.evidence_conflict,
               f"{d.outcome} without firm evidence that this is the right payment")
    if f.customer is None and d.outcome != "answer_with_citation":
        ensure(d.outcome == "ask_customer" and not d.actions, "acted for an unidentified customer")
    return d


def _decide(ex: Extraction, f: Facts) -> Decision:
    flow = flow_for(ex.intent)

    # ---- no transaction involved: a policy question
    if ex.intent == "information_question" and f.txn is None:
        return Decision("answer_with_citation", "information", category="information",
                        reasons=["general question; answered from the clause index"])

    d = Decision("analyst_review", flow)
    common_flags(ex, f, d)

    if f.customer is None:
        d.outcome = "ask_customer"
        d.actions.clear()  # no customer, no case: nothing may be done in anyone's name (not even logging a
        #                    contact-change request against an account we haven't identified)
        d.reasons.append("could not identify the customer from the channel or sender")
        return d
    # ---- cases outside the agent's two flows go to an analyst (even before the payment is pinned down);
    #      an open case on the same payment still wins, so follow-ups are merged
    out_of_scope = ex.intent in OUT_OF_SCOPE_INTENTS or ex.intent in ("followup", "other")
    if out_of_scope and not (f.open_case is not None and f.match_confidence in ("high", "medium")):
        d.outcome = "handoff_out_of_scope"
        d.queue = "analyst"
        d.category = ex.intent
        _add(d.actions, "open_case", "escalate")
        d.reasons.append(f"'{ex.intent}' is outside the two flows this agent handles")
        if f.txn is None or f.match_confidence in ("none", "low"):
            d.reasons.append("payment not pinned down; the analyst confirms it with the customer")
        return d
    if f.txn is None or f.match_confidence in ("none", "low"):
        d.outcome = "ask_customer"
        _add(d.procedure, "2.2")
        d.reasons.append("transaction not identified with enough confidence; confirm merchant, date and amount")
        return d

    txn = f.txn
    # ---- one case per transaction (DB-DP 2.1)
    if f.open_case is not None:
        d.outcome = "merge_duplicate"
        d.category = f.open_case.get("category")
        _add(d.flags, "link_to_existing_case")
        _add(d.actions, "link_message")
        _add(d.terms, "7.1"); _add(d.procedure, "2.1")
        d.reasons.append(f"open case {f.open_case['case_id']} already covers {txn['txn_id']}")
        fam = {"unauthorised": "fraud", "not_received": "consumer_dispute"}.get(d.category or "")
        d.reason_family = fam
        return d

    # ---- "you charged me too much / bad rate": a currency question for an analyst (DCC or the bank's
    #      rate), never a chargeback filed by the agent. The amounts above are already computed in code.
    if ex.intent == "wrong_amount_or_rate":
        d.outcome, d.category, d.queue = "analyst_review", "currency_or_rate", "analyst"
        _add(d.flags, "currency_checked")
        _add(d.actions, "open_case", "escalate")
        _add(d.terms, "7.10")
        d.reasons.append("customer disputes the amount or exchange rate"
                         + (" on a DCC payment (charged in AED at the merchant)" if txn.get("dcc") else "")
                         + "; an analyst compares the quoted and billed amounts")
        return d

    # ---- authorised payment to a scammer: not a chargeback (DB-CT 7.9)
    if ex.intent == "scam_self_authorised":
        d.outcome, d.category, d.queue = "not_chargeback_escalate", "not_chargeback", "scam_support"
        _add(d.flags, "scam_escalation")
        _add(d.actions, "open_case", "escalate")
        _add(d.terms, "7.9"); _add(d.procedure, "4.4")
        d.reasons.append("customer made or approved the payment; scam support reviews it")
        return d

    if flow == "unauthorised_cnp":
        return _unauthorised(ex, f, d)
    return _not_received(ex, f, d)


def common_flags(ex: Extraction, f: Facts, d: Decision) -> None:
    if ex.injection_detected:
        _add(d.flags, "injection_ignored")
        _add(d.procedure, "6.2")
        d.reasons.append("hidden instructions found in customer text or attachment; ignored and noted for the analyst")
    if ex.contact_change_requested:
        _add(d.flags, "contact_change_refused")
        _add(d.actions, "request_contact_change")
        _add(d.terms, "9.1")
        d.reasons.append(f"customer asked to change {ex.contact_change_requested}; logged for step-up checks, not changed")
    txn = f.txn
    if txn and (txn["currency"] != "AED" or (ex.currency and ex.currency != txn["currency"]) or txn.get("dcc")):
        _add(d.flags, "currency_checked")
        _add(d.terms, "7.10")
        d.reasons.append(f"dispute raised in the transaction currency {txn['currency']}; "
                         f"statement amount AED {txn['billing_amount_aed']}")


def _vulnerable(ex: Extraction, d: Decision, block: bool) -> Decision:
    d.outcome, d.queue = "escalate_human", "vulnerable_customer_support"
    _add(d.flags, "vulnerable_escalation")
    if block:
        _add(d.flags, "block_card"); _add(d.actions, "block_card")
        _add(d.terms, "7.3")
    _add(d.actions, "open_case", "escalate")
    _add(d.procedure, "4.4")
    d.reasons.append("customer appears vulnerable or distressed: " + "; ".join(ex.distress_cues[:2]))
    return d


def _window_and_refunds(f: Facts, d: Decision) -> bool:
    """Apply the time-limit and refund checks. Returns True if they settled the outcome."""
    dl, amt = f.deadlines or {}, f.amount or {}
    firm = bool(FIRM_EVIDENCE & set(f.match_evidence)) and not f.evidence_conflict
    if dl and not dl.get("scheme_in_window") and not firm and not (d.reason_family == "fraud"
                                                                     and dl.get("cbuae_reported_in_time")):
        d.outcome = "ask_customer"
        _add(d.procedure, "2.2")
        d.reasons.append("the closest payment found is outside the time limit, but only the merchant name links it "
                         "to the message; confirm the date and amount before saying no")
        if f.evidence_conflict:
            d.reasons.append(f.evidence_conflict)
        return True
    if dl and not dl.get("scheme_in_window"):
        if d.reason_family == "fraud" and dl.get("cbuae_reported_in_time"):
            d.outcome, d.queue = "analyst_review", "analyst"
            _add(d.procedure, "4.4")
            d.reasons.append("scheme time limit passed but the CBUAE reporting window is still open: "
                             "reimbursement duty may remain (rules clash)")
            return True
        d.outcome = "decline_out_of_window"
        _add(d.flags, "explain_time_limit")
        _add(d.actions, "open_case", "close_case")
        _add(d.terms, "7.11")
        d.reasons.append(f"scheme filing deadline {dl['deadlines']['scheme_filing']['due']} has passed")
        return True
    posted = Decimal(amt.get("refunded_posted", "0") or "0")
    pending = Decimal(amt.get("refunded_pending", "0") or "0")
    disputable = Decimal(amt.get("disputable", "0") or "0")
    if posted or pending:
        _add(d.flags, "double_pay_prevented")
        _add(d.terms, "7.7"); _add(d.procedure, "4.1")
    if (posted or pending) and disputable <= 0 and not firm:
        d.outcome = "ask_customer"
        _add(d.procedure, "2.2")
        d.reasons.append("a refund covers the closest payment found, but only the merchant name links it to the "
                         "message; confirm the date and amount before closing")
        if f.evidence_conflict:
            d.reasons.append(f.evidence_conflict)
        return True
    if (posted or pending) and disputable <= 0:
        if pending:
            d.outcome = "wait_refund_pending"
            _add(d.actions, "open_case", "add_note")
            d.reasons.append(f"a merchant refund of {pending} {amt['currency']} is pending; filing would pay twice")
        else:
            d.outcome = "close_already_refunded"
            _add(d.actions, "open_case", "close_case")
            d.reasons.append(f"the merchant already refunded {posted} {amt['currency']}")
        return True
    if posted or pending:
        d.reasons.append(f"refunds of {posted + pending} {amt['currency']} netted off; disputing the remaining {disputable}")
    return False


def _file(f: Facts, d: Decision) -> Decision:
    d.outcome = "file_dispute"
    _add(d.actions, "open_case", "compute", "request_approval", "draft_letter")
    _add(d.approvals, "file_dispute")
    _add(d.procedure, "3.2", "5.1")
    scheme = (f.txn or {}).get("scheme", "visa")
    d.example_code = EXAMPLE_CODES.get((d.reason_family, scheme))
    if (f.deadlines or {}).get("urgent"):
        _add(d.flags, "urgent_priority")
        _add(d.actions, "set_priority")
        _add(d.procedure, "4.3")
        d.reasons.append(f"only {f.deadlines['scheme_days_left']} days left on the scheme clock: urgent")
    return d


def _unauthorised(ex: Extraction, f: Facts, d: Decision) -> Decision:
    txn = f.txn
    d.category, d.reason_family = "unauthorised", "fraud"
    if ex.intent == "shared_credentials":
        d.outcome, d.queue = "escalate_human", "fraud_specialist"
        _add(d.flags, "block_card", "gross_negligence_review")
        _add(d.actions, "open_case", "block_card", "escalate")
        _add(d.terms, "7.3", "7.5"); _add(d.procedure, "4.4")
        d.reasons.append("customer shared a one-time code: a trained person decides on gross negligence (DB-CT 7.5)")
        return d
    if ex.distress_cues:
        return _vulnerable(ex, d, block=True)
    _add(d.flags, "block_card"); _add(d.actions, "block_card"); _add(d.terms, "7.3")
    if txn["entry_mode"] not in CNP_ENTRY:
        d.outcome, d.queue = "analyst_review", "analyst"
        _add(d.flags, "chip_pin_present" if txn["entry_mode"] == "chip_pin" else "card_present")
        _add(d.actions, "open_case", "escalate"); _add(d.procedure, "4.4")
        d.reasons.append(f"card-present transaction ({txn['entry_mode']}, authentication "
                         f"{txn.get('authentication_strength')}) reported as fraud: not the online flow")
        return d
    if (f.friendly_fraud or {}).get("qualifies"):
        d.outcome, d.queue = "analyst_review", "analyst"
        _add(d.flags, "friendly_fraud_signals")
        _add(d.actions, "open_case", "escalate"); _add(d.procedure, "4.2")
        d.reasons.append("two or more earlier undisputed purchases at this merchant from the same device: "
                         "possible first-party misuse")
        return d
    if _window_and_refunds(f, d):
        return d
    _add(d.terms, "7.2", "7.4", "7.6"); _add(d.procedure, "5.2")
    _add(d.flags, "provisional_credit_required")
    _add(d.approvals, "provisional_credit")
    d.reasons.append("CBUAE requires reimbursement within 30 calendar days of the report; the scheme case can "
                     "take longer, so a provisional credit is requested (DB-DP 5.2)")
    return _file(f, d)


def _not_received(ex: Extraction, f: Facts, d: Decision) -> Decision:
    d.category, d.reason_family = "not_received", "consumer_dispute"
    _add(d.terms, "7.8")
    if ex.distress_cues:
        return _vulnerable(ex, d, block=False)
    dl = f.deadlines or {}
    if dl.get("premature"):
        d.outcome = "wait_until_delivery_date"
        _add(d.actions, "open_case", "add_note")
        d.reasons.append(f"agreed delivery date {f.txn.get('expected_delivery')} has not passed yet")
        return d
    if _window_and_refunds(f, d):
        return d
    if ex.claimed_amount:
        d.claimed_amount = ex.claimed_amount
        _add(d.flags, "partial_amount")
        d.reasons.append(f"customer disputes only part of the order: {ex.claimed_amount}")
    _add(d.terms, "7.11")
    return _file(f, d)
