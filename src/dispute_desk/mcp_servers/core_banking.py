"""Mock core banking system: customers, cards, card blocks, contact-change requests."""

from __future__ import annotations

from ._base import MCPServer, add_tools, run_main
from .services import READ, REVERSIBLE, CoreBanking

NAME = "dunebridge-core-banking"


def build_server(conn) -> MCPServer:
    s = MCPServer(NAME, instructions="Mock core banking for Dunebridge Bank (fictional). Masked data only.")
    cb = CoreBanking(conn)
    add_tools(s, conn, NAME, [
        ("get_customer", READ, cb.get_customer, "Customer profile and cards (email masked)."),
        ("find_customer", READ, cb.find_customer, "Find customers by email, phone last 4, card last 4 or name."),
        ("list_cards", READ, cb.list_cards, "Cards of a customer."),
        ("block_card", REVERSIBLE, cb.block_card, "Block a card to stop further fraud (DB-CT 7.1). Can be unblocked."),
        ("unblock_card", REVERSIBLE, cb.unblock_card, "Unblock a card blocked earlier."),
        ("request_contact_change", REVERSIBLE, cb.request_contact_change,
         "Log a request to change phone, email or address. Never applies it: needs step-up checks (DB-CT 9.1)."),
    ])
    return s


def main(argv=None):
    run_main(build_server, argv)


if __name__ == "__main__":
    main()
