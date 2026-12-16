"""Mock card processor: transactions, authentication data, refunds, merchant history."""

from __future__ import annotations

from ._base import MCPServer, add_tools, run_main
from .services import READ, CardProcessor

NAME = "dunebridge-card-processor"


def build_server(conn) -> MCPServer:
    s = MCPServer(NAME, instructions="Mock card processor for Dunebridge Bank (fictional). Read-only.")
    cp = CardProcessor(conn)
    add_tools(s, conn, NAME, [
        ("search_transactions", READ, cp.search_transactions,
         "Fuzzy search of a card's or customer's transactions. `amount` matches the original amount or the AED "
         "billing amount; `merchant_query` tolerates typos and brand names."),
        ("get_transaction", READ, cp.get_transaction,
         "Full transaction: entry mode, 3-D Secure, device, notification date, refunds, authentication strength."),
        ("get_refunds", READ, cp.get_refunds, "Refunds the merchant sent or started for a transaction."),
        ("merchant_history", READ, cp.merchant_history, "Earlier transactions on the same card at the same merchant."),
        ("friendly_fraud_check", READ, cp.friendly_fraud_check,
         "Signals that a 'fraud' claim may be the cardholder's own purchase. Signals only; an analyst decides."),
    ])
    return s


def main(argv=None):
    run_main(build_server, argv)


if __name__ == "__main__":
    main()
