from decimal import Decimal

from dispute_desk.rules.money import (billing_amount_aed, convert, disputable_amount, parse_amount, q,
                                      remaining_credit)


def test_half_up_rounding():
    assert q("2.005") == Decimal("2.01") and q("2.004") == Decimal("2.00")


def test_conversion_and_fx_fee():
    assert convert("100", "USD", "AED") == Decimal("367.25")
    assert billing_amount_aed("100", "USD") == Decimal("376.43")       # +2.5% fee
    assert billing_amount_aed("367.25", "USD", dcc=True) == Decimal("367.25")  # DCC: already AED, no fee
    assert billing_amount_aed("100", "AED") == Decimal("100.00")


def test_posted_refund_reduces_disputable():
    a = disputable_amount("500", "AED", [{"amount": "200", "currency": "AED", "status": "posted"}])
    assert a.disputable == Decimal("300.00") and not a.double_pay_risk


def test_pending_refund_flags_double_pay():
    a = disputable_amount("500", "AED", [{"amount": "500", "currency": "AED", "status": "pending"}])
    assert a.disputable == Decimal("0.00") and a.double_pay_risk


def test_partial_claim_and_cap():
    assert disputable_amount("1214.68", "AED", [], "668.07").disputable == Decimal("668.07")
    capped = disputable_amount("100", "EUR", [], "150")
    assert capped.disputable == Decimal("100.00") and capped.notes


def test_refund_in_other_currency_is_converted():
    a = disputable_amount("367.25", "AED", [{"amount": "100", "currency": "USD", "status": "posted"}])
    assert a.disputable == Decimal("0.00")


def test_parse_amount_handles_commas_and_arabic_digits():
    assert parse_amount("AED 1,250.50 charged") == Decimal("1250.50")
    assert parse_amount("خصم ١٢٥٠ درهم") == Decimal("1250.00")
    assert parse_amount("no money here") is None


def test_remaining_credit_never_negative():
    assert remaining_credit("300", "300") == Decimal("0.00")
    assert remaining_credit("300", "350") == Decimal("0.00")
    assert remaining_credit("300", "100") == Decimal("200.00")
