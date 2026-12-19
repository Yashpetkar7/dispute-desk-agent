"""Amounts in Decimal: currency conversion, refunds netting, double-pay guard."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache

from ..config import REFERENCE_DIR
from ..contracts import ContractViolation, ensure, require

CENT = Decimal("0.01")
# No card payment comes near this. Anything bigger is a typo or an attack, and Decimal's default
# 28-digit precision can't round it to cents anyway.
MAX_AMOUNT = Decimal("1e15")
# Refund states the payment systems can report. Only posted and pending refunds reduce what can be disputed;
# the others are refunds that did not happen. An unknown state is an error, never silently ignored.
REFUND_STATUSES = {"posted", "pending", "failed", "reversed", "declined", "cancelled"}


def q(x: Decimal | str | int | float) -> Decimal:
    """Round to cents, half up (the one rounding rule for money in this project).

    requires: x is a finite number below MAX_AMOUNT in size
    ensures:  exactly two decimal places; never a negative zero
    """
    try:
        d = Decimal(str(x))
    except InvalidOperation:
        raise ContractViolation("requires", f"amount {x!r} is not a number") from None
    require(d.is_finite(), f"amount {x!r} is not a finite number")
    require(abs(d) < MAX_AMOUNT, f"amount {x!r} is too large to be a card amount")
    out = d.quantize(CENT, rounding=ROUND_HALF_UP)
    if out == 0:
        out = abs(out)  # "-0.00" must never reach a letter or a dispute
    ensure(out.as_tuple().exponent == -2, "amounts carry exactly two decimals")
    return out


@lru_cache(maxsize=1)
def _fx() -> dict:
    return json.loads((REFERENCE_DIR / "fx_rates.json").read_text(encoding="utf-8"))


def rate_to_aed(ccy: str) -> Decimal:
    try:
        return Decimal(_fx()["rates_to_aed"][ccy.upper()])
    except KeyError as e:
        raise ValueError(f"no reference rate for {ccy}") from e


def convert(amount: Decimal | str, from_ccy: str, to_ccy: str) -> Decimal:
    """requires: a finite amount; ensures: same currency is a no-op, and the sign never flips."""
    a = q(amount)
    if from_ccy.upper() == to_ccy.upper():
        return a
    out = q(Decimal(str(amount)) * rate_to_aed(from_ccy) / rate_to_aed(to_ccy))
    ensure((out >= 0) == (a >= 0) or out == 0, f"converting {a} {from_ccy} to {to_ccy} flipped its sign")
    return out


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
    except (InvalidOperation, ValueError):  # not a number, or too large to be a card amount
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

    requires: original >= 0; every refund >= 0 with a known status; claimed >= 0
    ensures:  0 <= disputable <= original; disputable + posted + pending refunds <= original
              (so a refunded amount can never be disputed again); currency unchanged
    """
    orig = q(original)
    require(orig >= 0, f"transaction amount {orig} is negative")
    posted = pending = Decimal("0")
    notes: list[str] = []
    for r in refunds or []:
        require(r.get("status") in REFUND_STATUSES, f"unknown refund status {r.get('status')!r}")
        amt = convert(r["amount"], r.get("currency", currency), currency)
        require(amt >= 0, f"refund amount {amt} is negative")
        if r["status"] == "posted":
            posted += amt
        elif r["status"] == "pending":
            pending += amt
    remaining = max(orig - posted - pending, Decimal("0"))
    want = q(claimed) if claimed is not None else orig
    require(want >= 0, f"claimed amount {want} is negative")
    if want > orig:
        notes.append(f"claimed {want} exceeds the transaction {orig}; capped")
        want = orig
    disputable = q(min(want, remaining))
    risk = pending > 0 and want > remaining
    if pending > 0:
        notes.append(f"merchant refund of {q(pending)} {currency} is pending")
    if posted > 0:
        notes.append(f"merchant already refunded {q(posted)} {currency}")
    ensure(Decimal(0) <= disputable <= orig, f"disputable {disputable} outside 0..{orig}")
    ensure(disputable == 0 or disputable + posted + pending <= orig,
           f"disputable {disputable} plus refunds {posted + pending} exceeds the transaction {orig}")
    return DisputeAmount(currency, orig, q(posted), q(pending), disputable, risk, notes)


def remaining_credit(disputable_aed: Decimal | str, already_credited_aed: Decimal | str) -> Decimal:
    """Provisional credit still allowed; never lets the bank credit a case twice.

    requires: both amounts >= 0
    ensures:  0 <= result <= disputable, and result + already credited <= disputable when anything is left
    """
    disp, done = q(disputable_aed), q(already_credited_aed)
    require(disp >= 0 and done >= 0, f"credit amounts must not be negative ({disp}, {done})")
    out = q(max(disp - done, Decimal("0")))
    ensure(Decimal(0) <= out <= disp, f"remaining credit {out} outside 0..{disp}")
    ensure(out == 0 or out + done == disp, "remaining credit does not add up")
    return out
