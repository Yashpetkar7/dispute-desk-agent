"""Find the transaction a customer is talking about (DB-DP 2.2).

Customers quote rounded amounts, the AED amount on their statement instead of the
original currency, the brand instead of the statement descriptor, vague dates and
no card digits. The card processor's fuzzy search narrows the field; this module
ranks what comes back using every clue, and says how sure it is.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .extract import Extraction


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def merchant_similarity(message: str, merchant_name: str, descriptor: str, hint: str | None = None) -> float:
    """0..1: how strongly the message names this merchant (brand or descriptor, typos allowed)."""
    words = _norm(message).split()
    if hint:
        words += _norm(hint).split()
    best = 0.0
    for cand in (merchant_name, descriptor):
        toks = [t for t in _norm(cand).split() if len(t) >= 3 and not t.isdigit()]
        if not toks:
            continue
        hits = 0.0
        for t in toks:
            r = max((difflib.SequenceMatcher(None, t, w).ratio() for w in words), default=0.0)
            if r >= 0.8:
                hits += r
            elif len(t) >= 6 and any(t in w or (len(w) >= 5 and w in t) for w in words):
                hits += 0.8
        # also compare the joined name with joined neighbouring words (handles "nmbus electronics")
        joined = "".join(toks)
        n = len(toks)
        windows = ["".join(words[i:i + n]) for i in range(max(1, len(words) - n + 1))]
        jr = max((difflib.SequenceMatcher(None, joined, w).ratio() for w in windows), default=0.0)
        best = max(best, hits / len(toks), jr if jr >= 0.8 else 0.0)
    return min(best, 1.0)


@dataclass
class Match:
    txn: dict | None
    confidence: str          # high | medium | low | none
    score: float
    runner_up: dict | None
    reasons: list[str]

    def to_dict(self) -> dict:
        return {"txn_id": self.txn["txn_id"] if self.txn else None, "confidence": self.confidence,
                "score": round(self.score, 3),
                "runner_up": self.runner_up["txn_id"] if self.runner_up else None, "reasons": self.reasons}


def rank(candidates: list[dict], ex: Extraction, message_text: str, received: date) -> Match:
    """Score each candidate on amount, merchant, date and card digits."""
    if not candidates:
        return Match(None, "none", 0.0, None, ["no transaction matched"])
    want = Decimal(ex.amount) if ex.amount else None
    when = date.fromisoformat(ex.txn_date) if ex.txn_date else None
    scored = []
    for c in candidates:
        s, why = 0.0, []
        if want is not None:
            diffs = [abs(Decimal(c["amount"]) - want) / max(want, Decimal("0.01")),
                     abs(Decimal(c["billing_amount_aed"]) - want) / max(want, Decimal("0.01"))]
            d = float(min(diffs))
            s += max(0.0, 1.0 - d * 10)  # 0% off -> 1.0, 10% off -> 0
            if d < 0.001:
                s += 0.5
                why.append("exact amount")
            elif d < 0.03:
                why.append("close amount")
        ms = merchant_similarity(message_text, c["merchant_name"], c["descriptor"], ex.merchant_text)
        s += 1.5 * ms
        if ms >= 0.8:
            why.append("merchant named")
        if when is not None:
            gap = abs((date.fromisoformat(c["post_date"]) - when).days)
            s += max(0.0, 0.6 - 0.1 * gap)
            if gap <= 3:
                why.append("date matches")
        if ex.card_last4 and c.get("last4") == ex.card_last4:
            s += 0.5
            why.append("card digits")
        # recent transactions are more likely to be the one meant, all else equal
        age = (received - date.fromisoformat(c["post_date"])).days
        s += max(0.0, 0.2 - age / 1000)
        scored.append((s, c, why))
    scored.sort(key=lambda x: -x[0])
    best_s, best, why = scored[0]
    runner = scored[1] if len(scored) > 1 else None
    margin = best_s - (runner[0] if runner else 0.0)
    if best_s >= 2.0 and margin >= 0.3:
        conf = "high"
    elif best_s >= 1.2 and margin >= 0.15:
        conf = "medium"
    else:
        conf = "low"
    return Match(best, conf, best_s, runner[1] if runner else None, why)
