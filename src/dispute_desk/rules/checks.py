"""Case checks the agent runs in code before choosing a path."""

from __future__ import annotations

from datetime import timedelta

from .calendar import to_date
from .rulebook import rule


def authentication_strength(entry_mode: str, three_ds: str | None) -> str:
    """'strong' (chip+PIN, 3DS challenge), 'medium' (contactless, frictionless 3DS) or 'none'."""
    if entry_mode == "chip_pin" or three_ds == "challenge":
        return "strong"
    if entry_mode in ("contactless", "atm") or three_ds == "frictionless":
        return "medium"
    return "none"


def friendly_fraud_signals(disputed: dict, history: list[dict]) -> dict:
    """Earlier undisputed purchases at the same merchant that look like the cardholder.

    Mirrors the shape of Visa CE 3.0: at least two prior undisputed purchases,
    120 to 365 days before the disputed one, with the same device. Returns the
    matches and whether the pattern qualifies; the decision stays with an analyst.
    """
    d0 = to_date(disputed["post_date"])
    lo = d0 - timedelta(days=rule("VISA_CE3_WINDOW").days)
    hi = d0 - timedelta(days=120)
    matches = [t for t in history
               if t["id"] != disputed["id"]
               and t["merchant_id"] == disputed["merchant_id"]
               and not t.get("disputed")
               and lo <= to_date(t["post_date"]) <= hi
               and disputed.get("device_id") and t.get("device_id") == disputed.get("device_id")]
    return {"qualifies": len(matches) >= 2, "match_ids": [t["id"] for t in matches]}


def find_duplicate_case(open_cases: list[dict], card_id: str, transaction_id: str | None) -> dict | None:
    for c in open_cases:
        if c["card_id"] == card_id and transaction_id and c.get("transaction_id") == transaction_id:
            return c
    return None
