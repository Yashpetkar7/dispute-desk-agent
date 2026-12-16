# Decisions

Short notes on choices made in week 1, and what still needs checking.

1. **Fictional bank.** Dunebridge Bank (بنك دونبريدج) is invented. Its terms and procedure are written for this
   project and follow the CBUAE rules where those apply.
2. **Public rule books are not committed.** They're copyrighted. `fetch` downloads them for personal study;
   `data/raw/` is git-ignored.
3. **Public parsers are unverified.** The build machine couldn't reach centralbank.ae, visa.com or
   mastercard.com, so the CBUAE, Visa, Mastercard and Sanadak profiles were tested on made-up text shaped like
   the real layouts. First job on a machine with access: run `fetch` and `ingest`, read a few clauses per source,
   and set `verified_parser=True` in `rag/sources.py` once a profile is right.
4. **Keyword search first, dense optional.** BM25 works offline and with no downloads. BGE-M3 + Chroma is an
   extra (`pip install -e .[dense]`) fused by reciprocal rank. Known gap: paraphrases ("how long" vs "how many
   days") can rank the right clause second with keywords alone.
5. **Deadlines and amounts in code.** The agent calls `compute_deadlines` and `compute_dispute_amount` and quotes
   them. Each rule in `rules/rulebook.py` has a status:
   - primary (read in the source): CBUAE 5.1.1.46, 5.1.1.47, Article 8 clocks
   - secondary (from an acquirer summary): 120-day filing, non-receipt 120 days from delivery, 540-day cap,
     Visa CE 3.0 window, Sanadak 30 days
   - to_verify: 15-day wait when no delivery date was agreed
   - bank: 10-day urgent threshold
   Islamic holiday dates are estimates and flagged in the output.
6. **Reason codes are examples.** Visa 10.4 / 13.1 etc. and Mastercard 4837 / 4853 etc. are in the labels as
   examples to check against the current rules; the labels score the reason-code family, not the code.
7. **Labels are kept apart.** `labels.jsonl` sits beside `bank.db`, not in it, so the agent can't see answers.
8. **Approvals are human-side only.** The MCP servers can request and check approvals but can't grant them.
   Granting needs an analyst's name via the CLI. An approval is single use and must match the case and action.
   Credits can never exceed the disputable amount in total.
9. **Fixed "today".** The simulation date is 1 Dec 2026 (`SIM_TODAY` in `config.py`), so labels and
   tests don't drift. Replaying a message uses its received date.
10. **MCP Python SDK v2.** Uses `mcp.server.mcpserver.MCPServer` (v2's name for FastMCP), with a fallback import
    for v1.
