"""Every clock on a card dispute, computed in code.

The agent calls `compute_clocks` and quotes the result; it never does date
arithmetic itself.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from .calendar import BusinessCalendar, default_calendar, to_date
from .rulebook import rule

FAMILIES = ("fraud", "consumer_dispute", "processing_error", "authorisation", "atm_cash")


@dataclass
class Deadline:
    name: str
    due: date
    rule_id: str
    basis: str

    def to_dict(self) -> dict:
        r = rule(self.rule_id)
        return {"name": self.name, "due": self.due.isoformat(), "rule_id": self.rule_id,
                "basis": self.basis, "citation": r.citation, "status": r.status}


@dataclass
class ClockReport:
    today: date
    deadlines: dict[str, Deadline] = field(default_factory=dict)
    scheme_days_left: int | None = None
    scheme_in_window: bool | None = None
    premature: bool = False
    cbuae_reported_in_time: bool | None = None
    urgent: bool = False
    warnings: list[str] = field(default_factory=list)

    def due(self, name: str) -> date | None:
        d = self.deadlines.get(name)
        return d.due if d else None

    def to_dict(self) -> dict:
        out = {k: v for k, v in asdict(self).items() if k != "deadlines"}
        out["today"] = self.today.isoformat()
        out["deadlines"] = {k: v.to_dict() for k, v in self.deadlines.items()}
        return out


def scheme_filing_deadline(family: str, processing_date: date | str,
                           expected_delivery: date | str | None = None, non_receipt: bool = False) -> Deadline:
    pdate = to_date(processing_date)
    if non_receipt and expected_delivery:
        exp = to_date(expected_delivery)
        by_expected = exp + timedelta(days=rule("SCHEME_NON_RECEIPT_120").days)
        cap = pdate + timedelta(days=rule("SCHEME_NON_RECEIPT_CAP_540").days)
        if by_expected <= cap:
            return Deadline("scheme_filing", by_expected, "SCHEME_NON_RECEIPT_120",
                            f"120 days from expected delivery {exp.isoformat()}")
        return Deadline("scheme_filing", cap, "SCHEME_NON_RECEIPT_CAP_540",
                        f"capped at 540 days from processing {pdate.isoformat()}")
    return Deadline("scheme_filing", pdate + timedelta(days=rule("SCHEME_FILING_120").days),
                    "SCHEME_FILING_120", f"120 days from processing {pdate.isoformat()}")


def compute_clocks(*, family: str, processing_date: date | str, complaint_received: date | str,
                   today: date | str, informed_date: date | str | None = None,
                   expected_delivery: date | str | None = None, non_receipt: bool = False,
                   calendar: BusinessCalendar | None = None) -> ClockReport:
    """All deadlines for one disputed transaction.

    family:             reason-code family (fraud, consumer_dispute, processing_error, authorisation)
    processing_date:    date the transaction posted
    complaint_received: date the bank first received the complaint
    informed_date:      date the customer was told about the transaction (SMS/app alert or statement);
                        defaults to the processing date
    expected_delivery:  agreed delivery/service date, for goods or services not received
    non_receipt:        True for "goods or services not received" (Visa 13.1 / Mastercard 4853 non-receipt);
                        turns on the expected-delivery clock and the too-early check
    """
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    cal = calendar or default_calendar()
    today_d, received = to_date(today), to_date(complaint_received)
    pdate = to_date(processing_date)
    rep = ClockReport(today=today_d)

    filing = scheme_filing_deadline(family, pdate, expected_delivery, non_receipt)
    rep.deadlines["scheme_filing"] = filing
    rep.scheme_days_left = (filing.due - today_d).days
    rep.scheme_in_window = rep.scheme_days_left >= 0
    rep.urgent = bool(rep.scheme_in_window and rep.scheme_days_left <= rule("DB_URGENT_10CD").days)

    if non_receipt:
        if expected_delivery:
            rep.premature = today_d <= to_date(expected_delivery)
        else:
            earliest = pdate + timedelta(days=rule("SCHEME_NON_RECEIPT_WAIT_15").days)
            rep.premature = today_d < earliest
            if rep.premature:
                rep.warnings.append(f"no delivery date: earliest filing {earliest.isoformat()} (rule to verify)")

    if family == "fraud":
        informed = to_date(informed_date or pdate)
        window_end = cal.add_business_days(informed, rule("CBUAE_REPORT_30BD").days)
        rep.deadlines["cbuae_report_window_end"] = Deadline(
            "cbuae_report_window_end", window_end, "CBUAE_REPORT_30BD",
            f"30 business days after customer informed {informed.isoformat()}")
        rep.cbuae_reported_in_time = received <= window_end
        rep.deadlines["cbuae_reimbursement_due"] = Deadline(
            "cbuae_reimbursement_due", received + timedelta(days=30), "CBUAE_REIMBURSE_30CD",
            f"30 calendar days after report {received.isoformat()}, unless investigation ends sooner")
        if cal.touches_approximate_holiday(informed, window_end):
            rep.warnings.append("report window crosses an estimated Islamic holiday date")

    rep.deadlines["complaint_ack"] = Deadline(
        "complaint_ack", cal.add_business_days(received, 2), "CBUAE_ACK_2BD", "2 business days after receipt")
    final = cal.add_business_days(received, 30)
    rep.deadlines["final_response"] = Deadline(
        "final_response", final, "CBUAE_FINAL_30BD", "30 business days after receipt")
    rep.deadlines["sanadak_eligible_from"] = Deadline(
        "sanadak_eligible_from", received + timedelta(days=30), "SANADAK_WAIT_30CD",
        "30 calendar days after the complaint")
    if cal.touches_approximate_holiday(received, final):
        rep.warnings.append("complaint clock crosses an estimated Islamic holiday date")
    return rep
