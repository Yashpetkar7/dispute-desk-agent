"""`dispute-desk` command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DEFAULT_DB, DEFAULT_LABELS, GENERATED_DIR, INDEX_DIR, load_env_file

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


def _model_or_exit(spec, pace=None):
    from .agent.models import make_model
    try:
        model = make_model(spec, pace=pace)
    except ValueError as e:
        sys.exit(str(e))
    problem = model.ping() if hasattr(model, "ping") else None
    if problem:
        sys.exit(problem)
    return model


def _cmd_agent(a):
    import asyncio
    from .agent.run import resume_case, run_inbox, write_jsonl
    if a.action == "resume":
        if not a.case:
            sys.exit("give the case id: dispute-desk agent resume CASE-XXXX")
        done = asyncio.run(resume_case(Path(a.db), a.case))
        print(json.dumps(done, indent=2, ensure_ascii=False, default=str))
        return
    model = _model_or_exit(a.model, a.pace)

    def show(r):
        print(f"{r.message_id}  {r.intent:<22} -> {r.outcome:<24} txn={r.txn_id or '-':<9} case={r.case_id or '-'}"
              + (f"  approvals={','.join(x['approval_id'] for x in r.approvals)}" if r.approvals else ""))

    results = asyncio.run(run_inbox(Path(a.db), model, message_ids=a.message or None, limit=a.limit,
                                    index_dir=Path(a.index_dir), reword_letters=a.reword_letters, on_result=show))
    if a.out:
        write_jsonl(results, Path(a.out))
        print(f"wrote {len(results)} results to {a.out}")
    elif len(results) == 1:
        print(json.dumps(results[0].summary(), indent=2, ensure_ascii=False, default=str))


def _cmd_eval(a):
    import asyncio
    from .evals.score import evaluate, write_report
    model = _model_or_exit(a.model, a.pace)
    rep = asyncio.run(evaluate(model, Path(a.db), Path(a.labels), index_dir=Path(a.index_dir), limit=a.limit))
    j, m = write_report(rep, Path(a.out))
    agg = rep["scores"]
    o = agg["overall_in_scope"]
    print(f"model {rep['model']}: {o['passed']}/{o['n']} in-flow cases pass every check; "
          f"out-of-scope routed {agg['out_of_scope_routing']['passed']}/{agg['out_of_scope_routing']['n']}; "
          f"safety violations {agg['safety_violations']}; wrong acting decisions {agg['unsafe_misses']}")
    st = rep.get("model_calls")
    if st:
        print(f"model calls: {st['ok']} answered, {st['failed']} failed and fell back to the keyword baseline, "
              f"{st['retries']} retried after a rate limit or server error, {st['waited_s']:.0f}s spent waiting")
    print(f"report: {m}\n        {j}")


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

    ag = sub.add_parser("agent", help="run the dispute agent over the inbox, or carry out approved steps")
    ag.add_argument("action", choices=["run", "resume"])
    ag.add_argument("case", nargs="?", help="case id (resume)")
    ag.add_argument("--message", action="append", help="message id (repeatable); default every new message")
    ag.add_argument("--limit", type=int)
    ag.add_argument("--model", default=None,
                    help="keyword (default, no model, or $DD_MODEL), gemini (Gemini Flash, key in GEMINI_API_KEY), "
                         "gemini:<model-id>, or any hosted model as openai:<model>@<base_url>")
    ag.add_argument("--pace", type=float, default=None,
                    help="seconds to leave between model calls, for free-tier limits (default $DD_MODEL_PACE or 0)")
    ag.add_argument("--reword-letters", action="store_true", help="let the model reword customer letters (number-checked)")
    ag.add_argument("--out", help="write full results with traces as JSONL")
    ag.add_argument("--db", default=str(DEFAULT_DB))
    ag.add_argument("--index-dir", default=str(INDEX_DIR))
    ag.set_defaults(fn=_cmd_agent)

    ev = sub.add_parser("eval", help="replay the inbox on a copy of the bank and score every case against the labels")
    ev.add_argument("--model", default=None, help="as for agent run; keyword = no-model baseline, gemini = Gemini Flash")
    ev.add_argument("--pace", type=float, default=None, help="as for agent run")
    ev.add_argument("--limit", type=int)
    ev.add_argument("--db", default=str(DEFAULT_DB))
    ev.add_argument("--labels", default=str(DEFAULT_LABELS))
    ev.add_argument("--index-dir", default=str(INDEX_DIR))
    ev.add_argument("--out", default=str(Path("reports")))
    ev.set_defaults(fn=_cmd_eval)

    a = p.parse_args(argv)
    load_env_file()   # .env in the dispute-desk folder (git-ignored), e.g. GEMINI_API_KEY; real env vars win
    a.fn(a)


if __name__ == "__main__":
    main()
