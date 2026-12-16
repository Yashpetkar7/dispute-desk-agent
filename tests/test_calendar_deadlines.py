from datetime import date

import pytest

from dispute_desk.rules.calendar import BusinessCalendar, default_calendar
from dispute_desk.rules.deadlines import compute_clocks, scheme_filing_deadline
from dispute_desk.rules.rulebook import RULES

cal = default_calendar()


def test_weekend_is_saturday_sunday():
    assert not cal.is_business_day("2026-11-07")  # Saturday
    assert not cal.is_business_day("2026-11-08")  # Sunday
    assert cal.is_business_day("2026-11-09")      # Monday


def test_national_day_is_not_a_business_day():
    assert not cal.is_business_day("2026-12-02")


def test_two_business_days_skip_weekend():
    # received Thursday -> Friday (1), Monday (2)
    assert cal.add_business_days("2026-11-05", 2) == date(2026, 11, 9)


def test_business_days_skip_national_day_block():
    # received Fri 27 Nov: Mon 30 Nov (1); 1-3 Dec holidays; Fri 4 Dec (2)
    assert cal.add_business_days("2026-11-27", 2) == date(2026, 12, 4)


def test_start_day_not_counted_and_zero():
    assert cal.add_business_days("2026-11-09", 0) == date(2026, 11, 9)
    assert cal.business_days_between("2026-11-09", "2026-11-16") == 5


def test_custom_calendar_without_holidays():
    plain = BusinessCalendar()
    assert plain.add_business_days("2026-12-01", 1) == date(2026, 12, 2)


def test_fraud_filing_is_120_days():
    d = scheme_filing_deadline("fraud", "2026-10-11")
    assert d.due == date(2027, 2, 8) and d.rule_id == "SCHEME_FILING_120"


def test_non_receipt_counts_from_expected_delivery():
    d = scheme_filing_deadline("consumer_dispute", "2026-08-01", expected_delivery="2026-09-08", non_receipt=True)
    assert d.due == date(2027, 1, 6) and d.rule_id == "SCHEME_NON_RECEIPT_120"


def test_non_receipt_capped_at_540_days():
    d = scheme_filing_deadline("consumer_dispute", "2025-01-01", expected_delivery="2026-06-01", non_receipt=True)
    assert d.due == date(2026, 6, 25) and d.rule_id == "SCHEME_NON_RECEIPT_CAP_540"


def test_out_of_window_and_urgent():
    late = compute_clocks(family="fraud", processing_date="2026-06-01", complaint_received="2026-11-03",
                          today="2026-11-03")
    assert late.scheme_in_window is False and late.urgent is False
    close = compute_clocks(family="fraud", processing_date="2026-07-15", complaint_received="2026-11-03",
                           today="2026-11-03")
    assert close.scheme_in_window and close.scheme_days_left == 9 and close.urgent


def test_premature_non_receipt():
    early = compute_clocks(family="consumer_dispute", processing_date="2026-10-20", complaint_received="2026-11-03",
                           today="2026-11-03", expected_delivery="2026-11-10", non_receipt=True)
    assert early.premature
    no_date = compute_clocks(family="consumer_dispute", processing_date="2026-10-25", complaint_received="2026-11-03",
                             today="2026-11-03", non_receipt=True)
    assert no_date.premature and no_date.warnings
    # a cancelled subscription is a consumer dispute but not non-receipt: never "too early"
    sub = compute_clocks(family="consumer_dispute", processing_date="2026-10-25", complaint_received="2026-11-03",
                         today="2026-11-03")
    assert not sub.premature


def test_cbuae_fraud_clocks():
    rep = compute_clocks(family="fraud", processing_date="2026-10-11", complaint_received="2026-11-03",
                         today="2026-11-03", informed_date="2026-10-11")
    assert rep.due("cbuae_report_window_end") == date(2026, 11, 20)
    assert rep.cbuae_reported_in_time is True
    assert rep.due("cbuae_reimbursement_due") == date(2026, 12, 3)
    assert rep.due("complaint_ack") == date(2026, 11, 5)
    assert rep.due("final_response") == date(2026, 12, 18)
    late = compute_clocks(family="fraud", processing_date="2026-09-01", complaint_received="2026-11-03",
                          today="2026-11-03", informed_date="2026-09-01")
    assert late.cbuae_reported_in_time is False


def test_unknown_family_rejected():
    with pytest.raises(ValueError):
        compute_clocks(family="vibes", processing_date="2026-10-01", complaint_received="2026-11-01",
                       today="2026-11-01")


def test_every_rule_has_source_and_status():
    for r in RULES.values():
        assert r.status in ("primary", "secondary", "to_verify", "bank")
        assert r.citation
