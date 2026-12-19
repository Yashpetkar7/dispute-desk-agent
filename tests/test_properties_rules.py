"""Property tests for the money and date rules (INVARIANTS.md rules 1 and 5).

Each test states an invariant and lets Hypothesis generate many inputs, including the edge cases:
zero, negative and huge amounts, sub-cent fractions, other currencies, boundary and holiday dates.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from dispute_desk.contracts import ContractViolation
from dispute_desk.rules.calendar import BusinessCalendar, default_calendar
from dispute_desk.rules.deadlines import FAMILIES, compute_clocks
from dispute_desk.rules.money import (MAX_AMOUNT, convert, disputable_amount, parse_amount, q,
                                      remaining_credit)

CCYS = ["AED", "USD", "EUR", "GBP", "SAR", "INR", "EGP", "PHP", "TRY"]
CAL = default_calendar()
HOLIDAYS = sorted(CAL.holidays)

# amounts: ordinary card amounts plus the awkward ones
money = st.one_of(
    st.decimals(min_value=0, max_value=100_000, places=2),
    st.sampled_from([Decimal("0"), Decimal("0.01"), Decimal("0.005"), Decimal("999999999999.99")]),
    st.decimals(min_value=0, max_value=10**12, places=3, allow_nan=False, allow_infinity=False),
)
any_number = st.one_of(
    st.decimals(allow_nan=True, allow_infinity=True),
    st.sampled_from([Decimal("-0.001"), Decimal("-5"), Decimal("1e30"), Decimal("-1e30"), Decimal("NaN")]),
)
statuses = st.sampled_from(["posted", "pending", "failed", "reversed"])
refunds = st.lists(st.fixed_dictionaries({"amount": money, "currency": st.sampled_from(CCYS), "status": statuses}),
                   max_size=4)
# dates: 2026-2027 (the years the holiday table covers), weighted towards holidays and their neighbours
near_holiday = st.builds(lambda h, k: h + timedelta(days=k), st.sampled_from(HOLIDAYS), st.integers(-3, 3))
dates = st.one_of(st.dates(date(2026, 1, 1), date(2027, 12, 31)), near_holiday)


# ------------------------------------------------------------------ money

@given(any_number)
@example(Decimal("-0.004"))
@settings(max_examples=400)
def test_rounding_is_one_rule_and_never_negative_zero(x):
    """q() rounds half up to cents, refuses what isn't a finite card amount, and never returns -0.00."""
    if not x.is_finite() or abs(x) >= MAX_AMOUNT:
        with pytest.raises(ContractViolation):
            q(x)
        return
    out = q(x)
    assert out.as_tuple().exponent == -2
    assert abs(out - x) <= Decimal("0.005")
    assert str(out) != "-0.00"


@given(money, st.sampled_from(CCYS), refunds, st.one_of(st.none(), money))
@settings(max_examples=500)
def test_disputable_never_negative_never_more_than_left_after_refunds(original, ccy, refs, claimed):
    """0 <= disputable <= original, and disputable + refunds never exceed the payment (no paying twice)."""
    assume(original < MAX_AMOUNT and (claimed is None or claimed < MAX_AMOUNT))
    try:
        a = disputable_amount(original, ccy, refs, claimed)
    except ContractViolation as e:  # only too-large converted refunds may be refused
        assert "too large" in str(e)
        return
    assert Decimal(0) <= a.disputable <= a.original
    assert a.currency == ccy
    if a.disputable > 0:
        assert a.disputable + a.refunded_posted + a.refunded_pending <= a.original
    if a.refunded_posted + a.refunded_pending >= a.original:
        assert a.disputable == 0  # already refunded: nothing left to dispute
    if claimed is not None:
        assert a.disputable <= q(claimed)


@given(money, st.sampled_from(CCYS))
def test_fully_refunded_payment_has_nothing_to_dispute(original, ccy):
    for status in ("posted", "pending"):
        a = disputable_amount(original, ccy, [{"amount": original, "currency": ccy, "status": status}])
        assert a.disputable == 0


@given(st.decimals(max_value=Decimal("-0.01"), min_value=-10**6, places=2), st.sampled_from(CCYS))
def test_negative_amounts_are_refused(neg, ccy):
    with pytest.raises(ContractViolation):
        disputable_amount(neg, ccy)
    with pytest.raises(ContractViolation):
        disputable_amount("100", ccy, claimed=neg)
    with pytest.raises(ContractViolation):
        disputable_amount("100", ccy, [{"amount": neg, "currency": ccy, "status": "posted"}])
    with pytest.raises(ContractViolation):
        remaining_credit("100", neg)


def test_unknown_refund_status_is_an_error_not_ignored():
    with pytest.raises(ContractViolation):
        disputable_amount("100", "AED", [{"amount": "100", "currency": "AED", "status": "processing"}])


@given(money, money)
@settings(max_examples=300)
def test_credit_room_never_lets_the_bank_credit_twice(disputable, credited):
    room = remaining_credit(disputable, credited)
    assert Decimal(0) <= room <= q(disputable)
    assert room == 0 or room + q(credited) == q(disputable)


@given(st.decimals(min_value=0, max_value=10**9, places=2), st.sampled_from(CCYS), st.sampled_from(CCYS))
def test_conversion_keeps_the_sign_and_same_currency_is_a_no_op(amount, a, b):
    out = convert(amount, a, b)
    assert out >= 0
    assert convert(amount, a, a) == q(amount)


@given(st.text(alphabet="0123456789٠١٢٣٤٥٦٧٨٩,.٫٬ AEDدرهمabc", max_size=40))
@settings(max_examples=400)
def test_parse_amount_never_crashes_and_never_goes_negative(text):
    """Arabic and Western digits, separators in odd places, huge numbers: a non-negative amount or None."""
    a = parse_amount(text)
    assert a is None or (a >= 0 and a.as_tuple().exponent == -2)


# ------------------------------------------------------------------ dates

@given(dates, st.integers(0, 60))
@settings(max_examples=400)
def test_business_days_land_on_business_days_and_count_exactly(start, n):
    end = CAL.add_business_days(start, n)
    if n == 0:
        assert end == start
        return
    assert end > start and CAL.is_business_day(end)
    assert CAL.business_days_between(start, end) == n
    assert end not in CAL.holidays and end.weekday() not in CAL.weekend


@given(dates, dates)
def test_business_days_between_is_bounded(a, b):
    n = CAL.business_days_between(a, b)
    assert 0 <= n <= max(0, (b - a).days)


def test_a_calendar_with_no_working_days_is_refused():
    with pytest.raises(ContractViolation):
        BusinessCalendar(weekend=frozenset(range(7))).add_business_days(date(2026, 1, 1), 1)


@given(st.sampled_from(FAMILIES), dates, st.integers(-3, 400), st.integers(0, 40), st.integers(0, 30),
       st.booleans(), st.one_of(st.none(), st.integers(-10, 200)))
@settings(max_examples=500)
def test_clocks_hold_their_promises(family, posted, lag, extra, informed_lag, non_receipt, delivery_off):
    """Every clock comes from code, and they agree with each other at boundary and holiday dates."""
    received = posted + timedelta(days=lag)
    today = received + timedelta(days=extra)
    informed = posted + timedelta(days=informed_lag)
    delivery = posted + timedelta(days=delivery_off) if delivery_off is not None else None
    rep = compute_clocks(family=family, processing_date=posted, complaint_received=received, today=today,
                         informed_date=informed, expected_delivery=delivery, non_receipt=non_receipt)
    filing = rep.due("scheme_filing")
    assert rep.scheme_days_left == (filing - today).days
    assert rep.scheme_in_window == (today <= filing)      # the deadline day itself is still in time
    if rep.urgent:
        assert 0 <= rep.scheme_days_left <= 10
    ack, final = rep.due("complaint_ack"), rep.due("final_response")
    assert CAL.is_business_day(ack) and ack > received and final >= ack
    if family == "fraud":
        end = rep.due("cbuae_report_window_end")
        assert CAL.business_days_between(informed, end) == 30
        assert rep.cbuae_reported_in_time == (received <= end)
    if non_receipt and delivery is not None:
        assert rep.premature == (today <= delivery)


@given(st.sampled_from(FAMILIES), st.dates(date(2028, 1, 1), date(2035, 12, 31)))
def test_clocks_outside_the_holiday_table_say_so(family, received):
    rep = compute_clocks(family=family, processing_date=received - timedelta(days=5),
                         complaint_received=received, today=received)
    assert any("holiday table has no dates" in w for w in rep.warnings)
