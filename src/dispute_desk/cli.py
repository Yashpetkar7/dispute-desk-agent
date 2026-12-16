"""`dispute-desk` command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DEFAULT_DB, GENERATED_DIR, INDEX_DIR

DENSE = {"auto": "auto", "on": True, "off": False}


def _cmd_fetch(a):
    from .rag.fetch import fetch_all
    fetch_all(only=a.source or None)


def _cmd_ingest(a):
    from .rag.index import build_index
    info = build_index(Path(a.index_dir), include_public=not a.bank_only, dense=DENSE[a.dense])
    print(json.dumps(info, indent=2, ensure_ascii=False))


def _cmd_search(a):
    from .rag.search import ClauseSearcher
    s = ClauseSearcher(Path(a.index_dir), dense=DENSE[a.dense])
    res = s.search(a.query, k=a.k, source_ids=a.source or None)
    print(f"mode={res.mode} low_confidence={res.low_confidence}")
    for h in res.hits:
        print(f"- {h.citation}  (coverage {h.query_coverage:.2f})\n    {h.clause.text[:220].replace(chr(10), ' ')}")


def _cmd_generate(a):
    from .synth.generate import generate
    summary = generate(seed=a.seed, n_customers=a.customers, n_txn=a.transactions, n_cases=a.cases,
                       out_dir=Path(a.out))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


def _cmd_rules(a):
    from .rules.rulebook import RULES
    for r in RULES.values():
        print(f"{r.rule_id:30} {r.status:10} {r.summary}\n{'':41}{r.citation}")


def _cmd_approvals(a):
    from .mcp_servers.db import connect
    from .mcp_servers.services import Refused, decide_approval
    conn = connect(a.db)
    if a.action == "list":
        for r in conn.execute("SELECT approval_id, case_id, action, payload_json, status, requested_at, reason "
                              "FROM approvals ORDER BY requested_at"):
            if a.all or r["status"] == "pending":
                print(dict(r))
        return
    if not a.approval_id or not a.analyst:
        sys.exit("approve/reject need an approval id and --analyst NAME")
    try:
        print(decide_approval(conn, a.approval_id, a.action == "approve", a.analyst, a.reason or ""))
    except Refused as e:
        sys.exit(str(e))


def _cmd_serve(a):
    from .mcp_servers import card_processor, case_management, core_banking
    mod = {"core-banking": core_banking, "card-processor": card_processor, "case-management": case_management}[a.system]
    mod.main(["--db", a.db])


def main(argv=None):
    p = argparse.ArgumentParser(prog="dispute-desk", description="Dispute Desk foundations (fictional Dunebridge Bank)")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="download the public rule books into data/raw/")
    f.add_argument("--source", action="append", help="source id (repeatable); default all")
    f.set_defaults(fn=_cmd_fetch)

    i = sub.add_parser("ingest", help="split sources into clauses and build the search index")
    i.add_argument("--index-dir", default=str(INDEX_DIR))
    i.add_argument("--bank-only", action="store_true", help="skip public rule books")
    i.add_argument("--dense", choices=["auto", "on", "off"], default="auto",
                   help="BGE-M3 + Chroma dense index (auto = when installed)")
    i.set_defaults(fn=_cmd_ingest)

    s = sub.add_parser("search", help="search clauses")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--source", action="append")
    s.add_argument("--index-dir", default=str(INDEX_DIR))
    s.add_argument("--dense", choices=["auto", "on", "off"], default="auto")
    s.set_defaults(fn=_cmd_search)

    g = sub.add_parser("generate", help="make the synthetic bank, transactions and labelled cases")
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--customers", type=int, default=500)
    g.add_argument("--transactions", type=int, default=20000)
    g.add_argument("--cases", type=int, default=300)
    g.add_argument("--out", default=str(GENERATED_DIR))
    g.set_defaults(fn=_cmd_generate)

    r = sub.add_parser("rules", help="list the deadline rules and where each comes from")
    r.set_defaults(fn=_cmd_rules)

    ap = sub.add_parser("approvals", help="analyst side: list, approve or reject requests (not exposed to the agent)")
    ap.add_argument("action", choices=["list", "approve", "reject"])
    ap.add_argument("approval_id", nargs="?")
    ap.add_argument("--analyst")
    ap.add_argument("--reason")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.set_defaults(fn=_cmd_approvals)

    sv = sub.add_parser("serve", help="run one mock system as an MCP server over stdio")
    sv.add_argument("system", choices=["core-banking", "card-processor", "case-management"])
    sv.add_argument("--db", default=str(DEFAULT_DB))
    sv.set_defaults(fn=_cmd_serve)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
