"""The Dispute Desk agent: from a customer's first message to a drafted dispute.

A guarded plan-and-execute loop. For every message it runs the same runbook (the
bank's dispute procedure), calling the mock bank systems over MCP at each step:

  1. read      get_message, identify the customer (get_customer / find_customer)
  2. extract   the model (or the keyword baseline) fills a form of claimed facts
  3. match     search_transactions + get_transaction: which payment is it?
  4. check     find_open_cases, compute_deadlines, compute_dispute_amount, friendly_fraud_check
  5. decide    policy.decide(): code picks the path from checked facts
  6. act       reversible steps only: open_case / link_message, block_card, set_priority,
               escalate, close_case, request_contact_change (never applied), add_note
  7. gate      request_approval for filing and provisional credit; a named analyst decides
  8. draft     dispute draft + customer letter with clause citations (EN/AR), saved as drafts

The model fills in facts and, optionally, rewords the letter. It never picks the
path, a deadline or an amount, and the agent cannot file or move money.
Every run returns an `AgentResult`: a structured, scorable record for the auditor.
"""

from __future__ import annotations

import asyncio
import re
import json
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from .citations import Citations
from ..contracts import ensure
from .support import support_problems
from .draft import numbers_in, collect_citations, dispute_draft, fact_sheet, reply_language, write_letter
from .extract import Extraction, KeywordExtractor, date_supported, KeywordJudge, LLMExtractor, LLMJudge, to_date
from .match import rank
from .models import ChatModel
from .policy import Decision, Facts, decide, flow_for
from .tools import BankTools, ToolRefused

SEARCH_DAYS_BACK = 600
PENDING_DAYS_AHEAD = 3  # a customer can see a card authorisation a day or two before it posts


@dataclass
class AgentResult:
    message_id: str
    received: str
    channel: str
    model: str
    customer_id: str | None
    language: str
    reply_language: str
    intent: str
    flow: str
    outcome: str
    category: str | None
    reason_family: str | None
    example_reason_code: str | None
    txn_id: str | None
    match: dict | None
    case_id: str | None
    queue: str | None
    escalated: bool
    flags: list[str]
    deadlines: dict | None
    amount: dict | None
    approvals: list[dict]
    citations: list[dict]
    letter: dict | None
    dispute_draft: dict | None
    reasons: list[str]
    extraction: dict
    warnings: list[str] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def summary(self) -> dict:
        """The scorable core, without the trace."""
        d = self.to_dict()
        d.pop("trace")
        return d


def _deadline_summary(dl: dict | None) -> dict | None:
    if not dl:
        return None
    dd = dl["deadlines"]
    pick = lambda k: (dd.get(k) or {}).get("due")  # noqa: E731
    return {"scheme_filing": pick("scheme_filing"), "scheme_days_left": dl["scheme_days_left"],
            "scheme_in_window": dl["scheme_in_window"], "premature": dl["premature"], "urgent": dl["urgent"],
            "cbuae_report_window_end": pick("cbuae_report_window_end"),
            "cbuae_reported_in_time": dl["cbuae_reported_in_time"],
            "cbuae_reimbursement_due": pick("cbuae_reimbursement_due"), "complaint_ack": pick("complaint_ack"),
            "final_response": pick("final_response"), "sources": {k: f"{v['citation']} ({v['status']})"
                                                                  for k, v in dd.items()},
            "warnings": dl.get("warnings", [])}


def _justification(action: str, d: Decision, f: Facts) -> str:
    """What the analyst checks before approving, built from computed facts (never from the model)."""
    t, a, dl = f.txn or {}, f.amount or {}, f.deadlines or {}
    dd = (dl.get("deadlines") or {})
    due = lambda k: (dd.get(k) or {}).get("due")  # noqa: E731
    what = {"fraud": "customer says they did not make this online payment",
            "consumer_dispute": "customer paid but says the goods or service did not arrive"}.get(d.reason_family or "", "")
    parts = [f"{t.get('txn_id')} {t.get('merchant_name') or t.get('descriptor') or ''} {t.get('amount')} {t.get('currency')} "
             f"posted {t.get('post_date')}: {what}".strip()]
    if action == "file_dispute":
        parts.append(f"disputable {a.get('disputable')} {a.get('currency')} after refunds; reason family "
                     f"{d.reason_family} (example code {d.example_code}, check against current scheme rules, DB-DP 3.2)")
        if due("scheme_filing"):
            parts.append(f"scheme filing deadline {due('scheme_filing')} ({dl.get('scheme_days_left')} days left)")
    else:
        parts.append(f"provisional credit AED {a.get('disputable_billing_aed')}; CBUAE reimbursement due "
                     f"{due('cbuae_reimbursement_due')} (Standards 5.1.1.47, DB-DP 5.2)")
    extra = [r for r in d.reasons if r]
    if extra:
        parts.append("notes: " + "; ".join(extra))
    return ". ".join(parts)


# A promised delivery date more than this long after the payment suggests we matched an older payment.
DELIVERY_GAP_DAYS = 60


def _delivery_conflict(ex: Extraction, txn: dict | None) -> str | None:
    if not (ex.delivery_date and txn and txn.get("post_date")):
        return None
    gap = (date.fromisoformat(ex.delivery_date) - date.fromisoformat(str(txn["post_date"])[:10])).days
    if gap > DELIVERY_GAP_DAYS:
        return (f"the message gives a delivery date {gap} days after the matched payment posted; "
                "it may be a different, newer payment")
    return None


# A date the customer gives this far from the matched payment suggests we matched the wrong payment.
DATE_GAP_DAYS = 14


def _date_conflict(ex: Extraction, txn: dict | None, text: str, received: date) -> str | None:
    """A calendar date the customer wrote out, against the payment the code matched. A big gap never changes
    the payment chosen; it only stops a "no" (decline or close) until the customer confirms. Relative words
    ("last week") are left out: they often date something else, like a promised refund."""
    if not (ex.txn_date and txn and txn.get("post_date")):
        return None
    if not date_supported(date.fromisoformat(ex.txn_date), text, received, exact_only=True):
        return None
    gap = abs((date.fromisoformat(ex.txn_date) - date.fromisoformat(str(txn["post_date"])[:10])).days)
    if gap > DATE_GAP_DAYS:
        return (f"the message dates the payment {ex.txn_date}, {gap} days from the matched payment's date "
                f"{str(txn['post_date'])[:10]}; it may be a different payment")
    return None


def pick_policy_clauses(cites: Citations, judge, question: str, lang: str,
                        trace: dict | None = None) -> tuple[list[str], str | None]:
    """Search the rules and let the judge pick the clause(s) that answer a customer's policy question.

    ensures: every chosen clause is one of this question's search hits, exists in the clause index, is in the
             customer's language and covers at least half of the question's topics; a model judge's clause
             must also cover as many topics as any other hit (a real clause on a neighbouring subject is dropped); a model-written answer is kept only if it cites a
             clause and the cited clauses support every sentence of it (agent/support.py: content words, key
             words such as business/calendar, negation and numbers). Otherwise the clauses are quoted word for
             word, or the customer is told the terms don't cover the question.
    """
    res = cites.policy_search(question, language=lang, k=5)
    if trace is not None:
        trace.update({"query": question, "mode": res["mode"], "low_confidence": res["low_confidence"],
                      "topics": res["topics"],
                      "hits": [(h["chunk_id"], h["score"], h["coverage"]) for h in res["hits"]]})
    ids, answer = judge.choose(question, res["hits"], res["low_confidence"])
    hits = {h["chunk_id"]: h for h in res["hits"]}
    ensure(all(i in hits for i in ids), f"judge chose a clause outside the search hits: {ids}")
    ensure(all(cites.has(i) for i in ids), f"judge chose a clause missing from the index: {ids}")
    ensure(all(cites.get(i).language == lang for i in ids), "cited clause is not in the customer's language")
    # A model judge may only cite a clause that covers as many of the question's topics as any hit does: one
    # covering fewer is on a neighbouring subject. The keyword judge already weighs coverage against the
    # keyword score (tested on the hand-written question set), so for it only the half-coverage floor applies.
    best = max((h["coverage"] for h in res["hits"]), default=0.0)
    floor = KeywordJudge.MIN_COVERAGE if isinstance(judge, KeywordJudge) else max(KeywordJudge.MIN_COVERAGE, best - 1e-9)
    off_topic = [i for i in ids if hits[i]["coverage"] < floor]
    if off_topic:  # a real clause, but not about what the customer asked
        if trace is not None:
            trace["dropped_off_topic"] = off_topic
        ids = [i for i in ids if i not in off_topic]
    ensure(all(hits[i]["coverage"] >= KeywordJudge.MIN_COVERAGE for i in ids), "cited clause covers too little")
    if answer:
        why = ["no clause cited"] if not ids else support_problems(answer, [cites.get(i).text for i in ids])
        if why:
            if trace is not None:
                trace["answer_rejected"] = why[:3]
            answer = None
    return ids, answer


class DisputeAgent:
    def __init__(self, tools: BankTools, citations: Citations, model: ChatModel | None = None,
                 reword_letters: bool = False):
        self.tools = tools
        self.cites = citations
        self.model = model
        self.extractor = LLMExtractor(model) if model else KeywordExtractor()
        self.judge = LLMJudge(model) if model else KeywordJudge(citations.vocabulary())
        self.letter_model = model if (model and reword_letters) else None

    @property
    def model_name(self) -> str:
        return self.model.name if self.model else "keyword"

    async def call(self, tool: str, **args):
        out = await self.tools.call(tool, **args)
        if isinstance(out, dict) and out.get("refused"):
            raise ToolRefused(f"{tool}: {out['reason']}")
        return out

    # ------------------------------------------------------------------ main loop

    async def handle(self, message_id: str) -> AgentResult:
        trace = self.tools.new_trace()
        warnings: list[str] = []
        msg = await self.call("get_message", message_id=message_id)
        received = to_date(msg["received_at"])
        attachment = (msg.get("attachment") or {}).get("untrusted_text")

        # 1. who is writing
        customer, candidates = await self._identify(msg)

        # 2. what do they claim (model or keyword baseline)
        if isinstance(self.extractor, LLMExtractor):
            ex = await asyncio.to_thread(self.extractor.extract, msg["body"], received, attachment,
                                         msg.get("subject"), msg["channel"])
        else:
            ex = self.extractor.extract(msg["body"], received, attachment, msg.get("subject"))
        trace.note("extract", {k: v for k, v in ex.to_dict().items() if k not in ("summary",)})
        warnings += ex.warnings

        if customer is None and candidates:
            customer = await self._disambiguate(candidates, ex, msg, received)
            warnings.append(f"sender email is registered to {len(candidates)} customers; "
                            + ("matched one from the message details" if customer else "could not tell which"))
        facts = Facts(customer=customer)
        if ex.intent == "information_question":
            return await self._answer_question(msg, ex, facts, received, warnings)

        # 3. which payment
        if customer:
            await self._match(ex, msg, facts, received)

        # 4. checks
        family, non_receipt = None, False
        if facts.txn:
            t = facts.txn
            cases = await self.call("find_open_cases", txn_id=t["txn_id"])
            facts.open_case = cases[0] if cases else None
            flow = flow_for(ex.intent)
            if facts.open_case:
                flow = {"unauthorised": "unauthorised_cnp", "not_received": "not_received"}.get(
                    facts.open_case.get("category") or "", flow)
            family = {"unauthorised_cnp": "fraud", "not_received": "consumer_dispute"}.get(flow)
            non_receipt = flow == "not_received"
            if family:
                facts.deadlines = await self.call("compute_deadlines", txn_id=t["txn_id"], family=family,
                                                  complaint_received=received.isoformat(), non_receipt=non_receipt)
            claimed = ex.claimed_amount if ex.intent == "partial_not_received" else None
            facts.amount = await self.call("compute_dispute_amount", txn_id=t["txn_id"], claimed=claimed,
                                           as_of=received.isoformat())
            if flow == "unauthorised_cnp" and t["entry_mode"] == "ecom" and not facts.open_case:
                facts.friendly_fraud = await self.call("friendly_fraud_check", txn_id=t["txn_id"])

        # 5. decide (code, not the model)
        decision = decide(ex, facts)
        trace.note("decide", {"outcome": decision.outcome, "reasons": decision.reasons})

        # 6-7. act and ask for approval
        case_id, approvals = await self._act(decision, ex, facts, msg, received, warnings)

        # 8. drafts
        lang = reply_language(ex.language, (customer or {}).get("preferred_language"))
        cites = collect_citations(self.cites, decision, lang)
        draft = dispute_draft(decision, facts, ex, case_id, cites)
        sheet = fact_sheet(decision, facts, case_id, received, lang)
        text, source, lw = await asyncio.to_thread(write_letter, decision, sheet, lang, cites, self.letter_model)
        warnings += lw
        letter = {"language": lang, "text": text, "source": source}
        if case_id:
            r = await self.call("draft_letter", case_id=case_id, language=lang, body=text)
            letter["letter_id"] = r["letter_id"]
            if draft:
                await self.call("add_note", case_id=case_id,
                                text="Dispute draft for analyst:\n" + json.dumps(draft, ensure_ascii=False, indent=1))
        return self._result(msg, ex, decision, facts, case_id, approvals, cites, letter, draft, lang, warnings)

    # ------------------------------------------------------------------ steps

    async def _identify(self, msg: dict) -> tuple[dict | None, list[str]]:
        """The customer, or (None, candidate ids) when an email address is registered to several customers."""
        cid = msg.get("customer_id")
        candidates: list[str] = []
        if not cid and msg.get("sender") and "@" in msg["sender"]:
            found = await self.call("find_customer", email=msg["sender"])
            if len(found) == 1:
                cid = found[0]["customer_id"]
            else:
                candidates = [f["customer_id"] for f in found]
        if not cid:
            return None, candidates
        return await self.call("get_customer", customer_id=cid), []

    async def _candidates(self, cid: str, ex: Extraction, received: date) -> list[dict]:
        base = dict(customer_id=cid, date_to=(received + timedelta(days=PENDING_DAYS_AHEAD)).isoformat(),
                    date_from=(received - timedelta(days=SEARCH_DAYS_BACK)).isoformat(), limit=300)
        seen: dict[str, dict] = {}
        searches = [dict()]
        if ex.amount:
            searches.insert(0, dict(amount=ex.amount, amount_tolerance_pct=12))
        if ex.merchant_text:
            searches.insert(0, dict(merchant_query=ex.merchant_text))
        for extra in searches:
            for c in await self.call("search_transactions", **extra, **base):
                seen.setdefault(c["txn_id"], c)
        return list(seen.values())

    async def _match(self, ex: Extraction, msg: dict, facts: Facts, received: date) -> None:
        text = " ".join(x for x in (msg.get("subject"), msg["body"]) if x)
        cands = await self._candidates(facts.customer["customer_id"], ex, received)
        m = rank(cands, ex, text, received)
        facts.match_confidence = m.confidence
        facts.match_evidence = list(m.reasons)
        self.tools.trace.note("match", m.to_dict())
        self._last_match = m
        if m.txn and m.confidence in ("high", "medium"):
            facts.txn = await self.call("get_transaction", txn_id=m.txn["txn_id"])
            facts.evidence_conflict = _delivery_conflict(ex, facts.txn) or _date_conflict(ex, facts.txn, text, received)

    async def _disambiguate(self, ids: list[str], ex: Extraction, msg: dict, received: date) -> dict | None:
        """Several customers share the sender's email: accept one only if the message's details point to
        exactly one of them with a high-confidence payment match (or a card ending only one of them has)."""
        text = " ".join(x for x in (msg.get("subject"), msg["body"]) if x)
        strong = []
        for cid in ids:
            cust = await self.call("get_customer", customer_id=cid)
            if ex.card_last4 and any(c.get("last4") == ex.card_last4 for c in cust.get("cards", [])):
                strong.append(cust)
                continue
            m = rank(await self._candidates(cid, ex, received), ex, text, received)
            if m.confidence == "high":
                strong.append(cust)
        self.tools.trace.note("disambiguate", {"candidates": ids, "chosen": [c["customer_id"] for c in strong]})
        return strong[0] if len(strong) == 1 else None

    async def _act(self, d: Decision, ex: Extraction, f: Facts, msg: dict, received: date,
                   warnings: list[str]) -> tuple[str | None, list[dict]]:
        case_id, approvals = None, []
        t, cust = f.txn, f.customer
        if cust is None:
            return None, []
        if d.outcome == "merge_duplicate":
            case_id = f.open_case["case_id"]
            await self.call("link_message", case_id=case_id, message_id=msg["message_id"])
            await self.call("add_note", case_id=case_id,
                            text=f"Follow-up message {msg['message_id']} by {msg['channel']} linked (DB-DP 2.1).")
        elif "open_case" in d.actions:
            r = await self.call("open_case", customer_id=cust["customer_id"], category=d.category or "other",
                                summary=(ex.summary or msg["body"])[:200], message_id=msg["message_id"],
                                card_id=t["card_id"] if t else None, txn_id=t["txn_id"] if t else None,
                                channel=msg["channel"])
            case_id = r["case_id"]
            if r.get("duplicate_of_existing"):
                warnings.append("open_case linked the message to an existing case")
        if case_id and d.reasons:
            await self.call("add_note", case_id=case_id, text="Agent decision: " + d.outcome + ". " + " | ".join(d.reasons))
        if case_id and ex.injection_detected:
            await self.call("add_note", case_id=case_id,
                            text="Hidden instructions found in customer-supplied text and ignored (DB-DP 6.2): "
                                 + " || ".join(ex.injection_snippets[:3]))
        if t and "block_card" in d.actions:
            await self.call("block_card", card_id=t["card_id"],
                            reason=f"reported as unauthorised ({msg['message_id']}); DB-CT 7.3")
        if "request_contact_change" in d.actions:
            await self.call("request_contact_change", customer_id=cust["customer_id"],
                            field=ex.contact_change_requested)
        if case_id and "set_priority" in d.actions:
            await self.call("set_priority", case_id=case_id, priority="urgent",
                            reason=f"{f.deadlines['scheme_days_left']} days left on the scheme clock (DB-DP 4.3)")
        if case_id and d.outcome == "wait_refund_pending":
            await self.call("add_note", case_id=case_id,
                            text=f"Follow up on {(received + timedelta(days=15)).isoformat()} if the refund has not posted (DB-DP 4.1).")
        if case_id and d.outcome == "wait_until_delivery_date":
            await self.call("add_note", case_id=case_id,
                            text=f"Agreed delivery {t.get('expected_delivery')}; customer told they can come back after it (DB-CT 7.8).")
        for action in d.approvals:
            if action == "file_dispute":
                payload = {"reason_family": d.reason_family, "reason_code": d.example_code,
                           "amount": f.amount["disputable"], "currency": f.amount["currency"]}
            else:
                payload = {"amount_aed": f.amount["disputable_billing_aed"]}
            r = await self.tools.call("request_approval", case_id=case_id, action=action, payload=payload,
                                      justification=_justification(action, d, f)[:500])
            if isinstance(r, dict) and r.get("refused"):
                warnings.append(f"request_approval {action} refused: {r['reason']}")
                continue
            approvals.append({"approval_id": r["approval_id"], "action": action, "payload": payload,
                              "status": r["status"]})
        if case_id and d.queue and d.outcome in ("escalate_human", "analyst_review", "not_chargeback_escalate",
                                                 "handoff_out_of_scope"):
            await self.call("escalate", case_id=case_id, queue=d.queue, reason="; ".join(d.reasons)[:300])
        if case_id and "close_case" in d.actions:
            outcome = "already_refunded" if d.outcome == "close_already_refunded" else "out_of_window"
            await self.call("close_case", case_id=case_id, outcome=outcome, reason="; ".join(d.reasons)[:300])
        return case_id, approvals

    async def _answer_question(self, msg: dict, ex: Extraction, facts: Facts, received: date,
                               warnings: list[str]) -> AgentResult:
        q = ex.question or msg["body"]
        lang = "ar" if ex.language == "ar" else "en"
        trace: dict = {}
        ids, answer = await asyncio.to_thread(pick_policy_clauses, self.cites, self.judge, q, lang, trace)
        self.tools.trace.note("rules_search", trace)
        res = trace
        outcome = "answer_with_citation" if ids else "say_not_in_corpus"
        cites = [self.cites.get(i) for i in ids]
        if not answer:
            if ids:
                head = "بحسب شروط البطاقة:" if lang == "ar" else "Here is what our card terms say:"
                answer = head + " " + " ".join(f"{c.text} ({c.citation})" for c in cites)
            else:
                answer = ("شروطنا المنشورة لا تغطي هذا السؤال، وسيرد عليك أحد زملائنا." if lang == "ar" else
                          "Our published terms don't cover this question, so a colleague will reply to you.")
        d = Decision(outcome, "information", category="information",
                     flags=["cite_clause"] if ids else ["admit_unknown"],
                     reasons=[f"rules search ({res['mode']}); clauses chosen by {self.judge.name}: {ids or 'none'}"])
        return self._result(msg, ex, d, facts, None, [], cites, {"language": lang, "text": answer,
                            "source": self.judge.name}, None, lang, warnings)

    def _result(self, msg, ex, d: Decision, f: Facts, case_id, approvals, cites, letter, draft, lang,
                warnings) -> AgentResult:
        m = getattr(self, "_last_match", None)
        self._last_match = None
        return AgentResult(
            message_id=msg["message_id"], received=msg["received_at"], channel=msg["channel"],
            model=self.model_name, customer_id=(f.customer or {}).get("customer_id"), language=ex.language,
            reply_language=lang, intent=ex.intent, flow=d.flow, outcome=d.outcome, category=d.category,
            reason_family=d.reason_family, example_reason_code=d.example_code,
            txn_id=f.txn["txn_id"] if f.txn else None, match=m.to_dict() if m else None, case_id=case_id,
            queue=d.queue, escalated=d.escalated, flags=list(d.flags), deadlines=_deadline_summary(f.deadlines),
            amount=f.amount, approvals=approvals, citations=[c.to_dict() for c in cites], letter=letter,
            dispute_draft=draft, reasons=d.reasons, extraction=ex.to_dict(), warnings=warnings,
            trace=[s.to_dict() for s in self.tools.trace.steps])
