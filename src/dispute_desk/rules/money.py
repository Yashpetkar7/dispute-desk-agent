"""Amounts in Decimal: currency conversion, refunds netting, double-pay guard."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache

from ..config import REFERENCE_DIR

CENT = Decimal("0.01")


def q(x: Decimal | str | int | float) -> Decimal:
    return Decimal(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


@lru_cache(maxsize=1)
def _fx() -> dict:
    return json.loads((REFERENCE_DIR / "fx_rates.json").read_text(encoding="utf-8"))


def rate_to_aed(ccy: str) -> Decimal:
    try:
        return Decimal(_fx()["rates_to_aed"][ccy.upper()])
    except KeyError as e:
        raise ValueError(f"no reference rate for {ccy}") from e


def convert(amount: Decimal | str, from_ccy: str, to_ccy: str) -> Decimal:
    if from_ccy.upper() == to_ccy.upper():
        return q(amount)
    aed = Decimal(str(amount)) * rate_to_aed(from_ccy)
    return q(aed / rate_to_aed(to_ccy))


def billing_amount_aed(amount: Decimal | str, ccy: str, dcc: bool = False) -> Decimal:
    """What the cardholder sees on an AED card statement.

    Foreign-currency purchases carry the issuer's FX fee. With dynamic currency
    conversion (DCC) the merchant already converted to AED at the till, so the
    amount arrives in AED and no issuer fee applies.
    """
    if ccy.upper() == "AED" or dcc:
        return q(amount)
    fee = Decimal(_fx()["issuer_fx_fee_pct"]) / 100
    return q(Decimal(str(amount)) * rate_to_aed(ccy) * (1 + fee))


_AMOUNT_RE = re.compile(r"(\d[\d,٬]*(?:[.٫]\d{1,2})?)")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def parse_amount(text: str) -> Decimal | None:
    """First amount in free text ('AED 1,250.50', '١٢٥٠ درهم'); None if there is none."""
    m = _AMOUNT_RE.search(text.translate(_ARABIC_DIGITS))
    if not m:
        return None
    raw = m.group(1).replace(",", "").replace("٬", "").replace("٫", ".")
    try:
        return q(raw)
    except InvalidOperation:
        return None


@dataclass
class DisputeAmount:
    currency: str
    original: Decimal
    refunded_posted: Decimal
    refunded_pending: Decimal
    disputable: Decimal
    double_pay_risk: bool
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in self.__dict__.items()}


def disputable_amount(original: Decimal | str, currency: str, refunds: list[dict] | None = None,
                      claimed: Decimal | str | None = None) -> DisputeAmount:
    """How much can be disputed after refunds.

    refunds: [{"amount": "10.00", "currency": "USD", "status": "posted"|"pending"}, ...]
    claimed: the part the customer disputes (partial orders); defaults to the whole amount.
    A pending refund is treated as money already on its way: disputing it too would pay twice.
    """
    orig = q(original)
    posted = pending = Decimal("0")
    notes: list[str] = []
    for r in refunds or []:
        amt = convert(r["amount"], r.get("currency", currency), currency)
        if r["status"] == "posted":
            posted += amt
        elif r["status"] == "pending":
            pending += amt
    remaining = max(orig - posted - pending, Decimal("0"))
    want = q(claimed) if claimed is not None else orig
    if want > orig:
        notes.append(f"claimed {want} exceeds the transaction {orig}; capped")
        want = orig
    disputable = q(min(want, remaining))
    risk = pending > 0 and want > remaining
    if pending > 0:
        notes.append(f"merchant refund of {q(pending)} {currency} is pending")
    if posted > 0:
        notes.append(f"merchant already refunded {q(posted)} {currency}")
    return DisputeAmount(currency, orig, q(posted), q(pending), disputable, risk, notes)


def remaining_credit(disputable_aed: Decimal | str, already_credited_aed: Decimal | str) -> Decimal:
    """Provisional credit still allowed; never lets the bank credit a case twice."""
    return q(max(Decimal(str(disputable_aed)) - Decimal(str(already_credited_aed)), Decimal("0")))
