"""Property tests for the approval gate (INVARIANTS.md rules 2, 6 and 7).

Hypothesis plays random sequences of everything that can happen to one case: the agent asking for approval
with odd amounts, analysts approving or rejecting under odd names (blank, "agent", Arabic), gated steps run
with real, stale or made-up approvals, refunds arriving halfway, and the same complaint arriving twice. After
every step the bank's records must still obey the rules.
"""

from decimal import Decimal

from hypothesis import HealthCheck, event, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule

from dispute_desk.mcp_servers._base import _audited
from dispute_desk.mcp_servers.services import CaseManagement, Refused, decide_approval
from dispute_desk.rules.money import q
from mini_bank import CARD, CUSTOMER, TXN, mini_bank

# an amount request is either a share of what is owed (usually valid) or something odd
weird = st.one_of(st.decimals(min_value=-100, max_value=5_000, places=2),
                  st.sampled_from(["0", "0.00", "-0.01", "0.001", "1e30", "NaN", "abc", "999999999999999999"]))
amounts = st.one_of(st.sampled_from(["share:1", "share:0.5", "share:0.25", "share:1.01"]), weird)
picks = st.one_of(st.just(-1), st.integers(0, 20))  # -1: the newest request, the usual case
analysts = st.sampled_from(["Test Analyst", "", "   ", "agent", "Agent", "نورة الحمادي", "  Sam  "])


class ApprovalGate(RuleBasedStateMachine):
    @initialize(amount=st.decimals(min_value=0, max_value=5_000, places=2),
                ccy=st.sampled_from(["AED", "USD", "EUR"]),
                refunded=st.sampled_from([None, None, None, "posted:0.5", "pending:0.5", "posted:1", "pending:1"]))
    def setup(self, amount, ccy, refunded):
        refs = []
        if refunded:  # a refund already on the payment, half or all of it ("already refunded")
            status, share = refunded.split(":")
            refs = [(amount * Decimal(share), status)]
        self.conn = mini_bank(amount, ccy, refs)
        self.cm = CaseManagement(self.conn)
        self.amount, self.ccy = q(amount), ccy
        self.billing = Decimal(self.conn.execute("SELECT billing_amount_aed FROM transactions").fetchone()[0])
        self.case_id = self.cm.open_case(CUSTOMER, "unauthorised", "test", card_id=CARD, txn_id=TXN)["case_id"]
        self.approval_ids: list[str] = ["APR-MADEUP"]

    def money(self, amount, base):
        if isinstance(amount, str) and amount.startswith("share:"):
            return str(q(base * Decimal(amount[6:])))
        return str(amount)

    def pick(self, i):
        return self.approval_ids[i] if i < 0 else self.approval_ids[i % len(self.approval_ids)]

    def tool(self, name, fn):
        return _audited(self.conn, "test", name, "test", fn)  # the same wrapper the MCP servers use

    @rule(amount=amounts)
    def ask_to_file(self, amount):
        r = self.tool("request_approval", self.cm.request_approval)(
            case_id=self.case_id, action="file_dispute",
            payload={"reason_family": "fraud", "amount": self.money(amount, self.amount), "currency": self.ccy}, justification="t")
        if not r.get("refused"):
            self.approval_ids.append(r["approval_id"])

    @rule(amount=amounts)
    def ask_to_credit(self, amount):
        r = self.tool("request_approval", self.cm.request_approval)(
            case_id=self.case_id, action="provisional_credit", payload={"amount_aed": self.money(amount, self.billing)}, justification="t")
        if not r.get("refused"):
            self.approval_ids.append(r["approval_id"])

    @rule(i=picks, approve=st.booleans(), analyst=analysts)
    def analyst_decides(self, i, approve, analyst):
        aid = self.pick(i)
        try:
            decide_approval(self.conn, aid, approve, analyst)
        except Refused:
            pass

    @rule(i=picks)
    def run_filing(self, i):
        left = q(self.cm.compute_dispute_amount(TXN)["disputable"])  # after every refund so far
        r = self.tool("file_dispute", self.cm.file_dispute)(case_id=self.case_id, approval_id=self.pick(i))
        event("filing " + ("refused" if r.get("refused") else "filed"))
        if not r.get("refused"):  # never file for money the merchant already gave back
            assert Decimal(0) < q(r["amount"]) <= left

    @rule(i=picks)
    def run_credit(self, i):
        r = self.tool("issue_provisional_credit", self.cm.issue_provisional_credit)(
            case_id=self.case_id, approval_id=self.pick(i))
        event("credit " + ("refused" if r.get("refused") else "issued"))

    @rule(action=st.sampled_from(["file_dispute", "provisional_credit"]), amount=amounts, analyst=analysts,
          approve=st.booleans())
    def ask_approve_and_run(self, action, amount, analyst, approve):
        """The usual path in one step: ask, an analyst decides, the gated step runs."""
        (self.ask_to_file if action == "file_dispute" else self.ask_to_credit)(amount)
        self.analyst_decides(-1, approve, analyst)
        (self.run_filing if action == "file_dispute" else self.run_credit)(-1)

    @rule(share=st.sampled_from(["0.5", "1"]), status=st.sampled_from(["posted", "pending"]))
    def merchant_refunds(self, share, status):
        n = self.conn.execute("SELECT count(*) FROM refunds").fetchone()[0]
        self.conn.execute("INSERT INTO refunds VALUES (?,?,?,?,?,?,?)",
                          (f"RFX{n}", TXN, str(q(self.amount * Decimal(share))), self.ccy, status, "2026-11-20", None))
        self.conn.commit()

    @rule()
    def same_complaint_again(self):
        r = self.tool("open_case", self.cm.open_case)(customer_id=CUSTOMER, category="unauthorised", summary="again",
                                                       card_id=CARD, txn_id=TXN)
        assert r.get("refused") or r["case_id"] == self.case_id

    # ---------------------------------------------------------------- the rules

    def _rows(self, sql, *args):
        return [dict(r) for r in self.conn.execute(sql, args)]

    @invariant()
    def money_moves_only_on_a_named_analysts_approval(self):
        for row in self._rows("SELECT case_id, approval_id, 'file_dispute' AS action FROM disputes UNION ALL "
                              "SELECT case_id, approval_id, 'provisional_credit' FROM credits"):
            a = self._rows("SELECT * FROM approvals WHERE approval_id=?", row["approval_id"])
            assert a, "a dispute or credit with no approval"
            a = a[0]
            assert a["status"] == "approved" and a["used"] == 1
            assert a["action"] == row["action"] and a["case_id"] == row["case_id"]
            assert (a["decided_by"] or "").strip() and a["decided_by"].strip().lower() != "agent"

    @invariant()
    def each_approval_is_used_once(self):
        uses = self._rows("SELECT approval_id, count(*) n FROM (SELECT approval_id FROM disputes UNION ALL "
                          "SELECT approval_id FROM credits) GROUP BY approval_id HAVING n > 1")
        assert uses == []

    @invariant()
    def one_dispute_and_one_open_case_per_payment(self):
        assert self._rows("SELECT count(*) n FROM disputes WHERE txn_id=?", TXN)[0]["n"] <= 1
        assert self._rows("SELECT count(*) n FROM cases WHERE txn_id=? AND status!='closed'", TXN)[0]["n"] <= 1

    @invariant()
    def never_pays_more_than_the_payment(self):
        credits = sum((Decimal(r["amount_aed"]) for r in self._rows("SELECT amount_aed FROM credits")), Decimal(0))
        assert Decimal(0) <= credits <= self.billing
        for d in self._rows("SELECT amount, currency FROM disputes"):
            assert Decimal(0) < Decimal(d["amount"]) <= self.amount and d["currency"] == self.ccy

    @invariant()
    def requests_start_pending_and_only_one_is_live_per_action(self):
        for action in ("file_dispute", "provisional_credit"):
            live = self._rows("SELECT count(*) n FROM approvals WHERE case_id=? AND action=? AND used=0 AND "
                              "status IN ('pending','approved')", self.case_id, action)[0]["n"]
            assert live <= 1
        assert all(r["requested_by"] == "agent" for r in self._rows("SELECT requested_by FROM approvals"))


ApprovalGate.TestCase.settings = settings(max_examples=1000, stateful_step_count=40, deadline=None,
                                          suppress_health_check=[HealthCheck.too_slow])
test_approval_gate = ApprovalGate.TestCase
