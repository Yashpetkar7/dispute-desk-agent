"""SQLite schema shared by the synthetic data generator and the mock systems."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
  customer_id TEXT PRIMARY KEY, full_name TEXT NOT NULL, name_ar TEXT, preferred_language TEXT NOT NULL,
  email TEXT, phone_masked TEXT, phone_last4 TEXT, emirate TEXT, segment TEXT,
  is_vulnerable INTEGER NOT NULL DEFAULT 0, joined DATE);
CREATE TABLE IF NOT EXISTS cards (
  card_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES customers, scheme TEXT NOT NULL,
  product TEXT NOT NULL, last4 TEXT NOT NULL, status TEXT NOT NULL, issued DATE, expiry TEXT);
CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY, customer_id TEXT, kind TEXT, first_seen DATE);
CREATE TABLE IF NOT EXISTS merchants (
  merchant_id TEXT PRIMARY KEY, name TEXT NOT NULL, descriptor TEXT NOT NULL, mcc TEXT, category TEXT,
  country TEXT, currency TEXT, channel TEXT, recurring INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS transactions (
  txn_id TEXT PRIMARY KEY, card_id TEXT NOT NULL REFERENCES cards, merchant_id TEXT NOT NULL REFERENCES merchants,
  auth_ts TEXT NOT NULL, post_date DATE NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL,
  billing_amount_aed TEXT NOT NULL, entry_mode TEXT NOT NULL, three_ds TEXT, device_id TEXT, ip_country TEXT,
  dcc INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'posted', expected_delivery DATE,
  descriptor TEXT NOT NULL, recurring INTEGER NOT NULL DEFAULT 0, disputed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_txn_card_date ON transactions(card_id, post_date);
CREATE TABLE IF NOT EXISTS notifications (
  notification_id TEXT PRIMARY KEY, txn_id TEXT NOT NULL, channel TEXT NOT NULL, sent_date DATE NOT NULL);
CREATE INDEX IF NOT EXISTS ix_notif_txn ON notifications(txn_id);
CREATE TABLE IF NOT EXISTS refunds (
  refund_id TEXT PRIMARY KEY, txn_id TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL,
  status TEXT NOT NULL, created_date DATE NOT NULL, posted_date DATE);
CREATE INDEX IF NOT EXISTS ix_refund_txn ON refunds(txn_id);
CREATE TABLE IF NOT EXISTS inbox (
  message_id TEXT PRIMARY KEY, received_at TEXT NOT NULL, channel TEXT NOT NULL, customer_id TEXT,
  sender TEXT, subject TEXT, body TEXT NOT NULL, attachment_name TEXT, attachment_text TEXT,
  status TEXT NOT NULL DEFAULT 'new');
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, card_id TEXT, txn_id TEXT, category TEXT,
  status TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal', opened_at TEXT NOT NULL, channel TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS case_messages (case_id TEXT NOT NULL, message_id TEXT NOT NULL, PRIMARY KEY (case_id, message_id));
CREATE TABLE IF NOT EXISTS case_notes (
  note_id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, ts TEXT NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals (
  approval_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, action TEXT NOT NULL, payload_json TEXT NOT NULL,
  status TEXT NOT NULL, requested_at TEXT NOT NULL, requested_by TEXT NOT NULL,
  decided_at TEXT, decided_by TEXT, reason TEXT, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS disputes (
  dispute_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, txn_id TEXT NOT NULL, scheme TEXT NOT NULL,
  reason_family TEXT NOT NULL, reason_code TEXT, amount TEXT NOT NULL, currency TEXT NOT NULL,
  filed_at TEXT NOT NULL, approval_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS credits (
  credit_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, amount_aed TEXT NOT NULL, kind TEXT NOT NULL,
  approval_id TEXT NOT NULL, issued_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS card_events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT, card_id TEXT NOT NULL, ts TEXT NOT NULL, action TEXT NOT NULL,
  reason TEXT, actor TEXT);
CREATE TABLE IF NOT EXISTS contact_change_requests (
  request_id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, field TEXT NOT NULL, ts TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS letters (
  letter_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, ts TEXT NOT NULL, language TEXT, body TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, server TEXT NOT NULL, tool TEXT NOT NULL,
  tier TEXT NOT NULL, args_json TEXT, outcome TEXT NOT NULL);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


_LONG_DIGITS = re.compile(r"\b(?:\d[ -]?){12,19}\b")
_PHONE = re.compile(r"\+?\d[\d ]{7,}\d")


def mask_text(s: str) -> str:
    """Mask anything that looks like a card number (keep last 4) or a phone number in logs."""
    s = _LONG_DIGITS.sub(lambda m: "****" + re.sub(r"\D", "", m.group())[-4:], s)
    return _PHONE.sub(lambda m: "***" + re.sub(r"\D", "", m.group())[-2:], s)


def audit(conn: sqlite3.Connection, server: str, tool: str, tier: str, args: dict, outcome: str) -> None:
    conn.execute("INSERT INTO audit_log(ts, server, tool, tier, args_json, outcome) VALUES (?,?,?,?,?,?)",
                 (now_iso(), server, tool, tier, mask_text(json.dumps(args, ensure_ascii=False, default=str)),
                  mask_text(outcome)[:500]))
    conn.commit()
