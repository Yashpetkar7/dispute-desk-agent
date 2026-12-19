"""A tiny in-memory bank for property tests: one customer, one card, one payment, built per example."""

from __future__ import annotations

import sqlite3
from decimal import Decimal

from dispute_desk.mcp_servers.db import init_schema
from dispute_desk.rules.money import billing_amount_aed, q

CUSTOMER, CARD, MERCHANT, TXN = "C0001", "K0001", "M0001", "T0001"


def mini_bank(amount: Decimal, currency: str = "AED", refunds: list[tuple[Decimal, str]] = (),
              post_date: str = "2026-11-10", entry_mode: str = "ecom") -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    init_schema(conn)
    conn.execute("INSERT INTO customers VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                 (CUSTOMER, "Test Customer", "عميل تجريبي", "en", "test@example.com", "+971****1234", "1234",
                  "Dubai", "retail", 0, "2020-01-01"))
    conn.execute("INSERT INTO cards VALUES (?,?,?,?,?,?,?,?)",
                 (CARD, CUSTOMER, "visa", "classic", "4242", "active", "2024-01-01", "2028-01"))
    conn.execute("INSERT INTO merchants VALUES (?,?,?,?,?,?,?,?,?)",
                 (MERCHANT, "Desert Gadgets", "DESERT GADGETS DXB", "5732", "electronics", "AE", currency, "ecom", 0))
    conn.execute("INSERT INTO transactions(txn_id, card_id, merchant_id, auth_ts, post_date, amount, currency, "
                 "billing_amount_aed, entry_mode, three_ds, descriptor) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                 (TXN, CARD, MERCHANT, post_date + "T10:00:00", post_date, str(q(amount)), currency,
                  str(billing_amount_aed(amount, currency)), entry_mode, None, "DESERT GADGETS DXB"))
    for i, (amt, status) in enumerate(refunds):
        conn.execute("INSERT INTO refunds VALUES (?,?,?,?,?,?,?)",
                     (f"RF{i}", TXN, str(q(amt)), currency, status, post_date, None))
    conn.commit()
    return conn
