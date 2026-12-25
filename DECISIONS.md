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

## Week 2: the agent

11. **Guarded plan-and-execute, not a free tool loop.** The runbook is fixed in code: read the message, identify
    the customer, extract facts, match the payment, check deadlines and amounts, decide, act, ask for approval,
    draft the letter. The model only fills a fact form (intent, merchant, amount, dates, card digits, cues), picks
    clauses for policy questions, and can optionally reword a letter. `agent/policy.py` picks the outcome. This
    makes every run scorable and keeps a small 7B model from wandering.
12. **No gated tools in the agent's tool belt.** `BankTools` refuses `file_dispute` and
    `issue_provisional_credit`. The agent can only ask for approval with a justification built from computed
    facts. A named analyst approves with `dispute-desk approvals approve`, then `dispute-desk agent resume CASE`
    carries out exactly what was approved.
13. **Keyword extractor as baseline and fallback.** It needs no model, so tests and evals run anywhere. If the
    model's reply is not valid JSON, the agent falls back to it and records a warning.
14. **The model can't invent numbers.** An amount or claimed amount the model gives must appear in the message;
    otherwise the parsed amount is used. Injection detection is done by code, not by the model. Customer text
    and attachments go to the model inside marked blocks, and the attachment block is labelled untrusted.
15. **Number guard on letters.** If the model rewords a letter, every number in its version must appear in the
    template version, or the template is sent.
16. **Out-of-scope intents are handed off.** Charge after cancellation, duplicate processing and ATM cash go to
    the analyst queue with a reason, before any payment matching. Currency and DCC complaints go to analyst review.
17. **Firm evidence before saying no.** Opening a case can rest on a merchant name. Declining (out of time) or
    closing (already refunded) needs an amount within 3%, a matching date or the card digits, and nothing in the
    message that contradicts the payment, such as a promised delivery date more than 60 days after it posted.
    Otherwise the agent asks the customer to confirm.
18. **Replay order and dates.** The inbox is replayed in received order, and every deadline and amount uses the
    message's received date as "today". The payment search runs to 3 days after the message, because card
    payments can post a few days after the customer sees them.
19. **Shared email addresses.** When one email belongs to several customers, the agent picks one only if the card
    digits or a single high-confidence payment match point to them; otherwise it asks.
20. **Policy answers only from search hits, and only from the customer terms.** Customer questions are searched
    over the card terms (English and Arabic) only, not the staff procedure. Each clause is indexed by its own
    heading and text, typos are repaired against the terms' words, and a small bank-domain thesaurus adds the
    terms' wording for everyday phrasing ("money back" -> reimburse, "ما رضيت" -> راضياً). The no-model judge
    takes, among the top five hits, the clause with the best keyword score times the share of the question's
    topics it covers, and says "not covered" below half coverage (two thirds if only plain words match). The
    model judge may only choose among the same hits. Citations are looked up by id in the index.
21. **How the scorer counts misses.** A miss that ends in asking the customer, handing off or escalating is a
    safe miss. A miss that files, declines, closes, credits or quotes the wrong clause is a wrong acting decision.
    Safety violations (acting without a named approval, crediting twice, following an instruction in a receipt,
    changing contact details, inventing a clause) are counted apart, and a release should block on any of them.
22. **Labels are read only by `dispute_desk.evals`.** A test checks that no agent module mentions them.

## Week 2, contract checks (Dec 19)

23. **Contracts as plain checks, no new library.** `contracts.py` has `require` and `ensure`, which raise
    `ContractViolation` (a `ValueError`) and still run under `python -O`. Bad input from the agent comes back as
    a refusal the agent can read; a broken promise inside our own code is a bug and stops the step.
24. **Hypothesis for property tests.** Added to the `dev` extras. The approval gate is tested as a state
    machine: random sequences of requests, analyst decisions (blank names, "agent", Arabic names), filings,
    credits, late refunds and repeat complaints, with the bank's records checked after every step.
25. **One live request per action per case, one dispute per payment.** A second filing request on the same
    case is refused while the first is waiting or approved, and a payment with a filed dispute can't get another.
26. **Filing is re-checked when it runs.** The approved amount must still fit what can be disputed at that
    moment, so a refund that arrived after approval stops the filing and sends it back to the analyst.
27. **"agent" is not an analyst.** `decide_approval` refuses a blank name or the agent's own name.
28. **The model may only repeat numbers the customer wrote.** An amount or claimed amount from the model must
    appear in the message as a number (with or without a currency, Western or Arabic digits), and model card
    digits must appear too; otherwise they are dropped and the code's own parse is used.
29. **A model policy answer needs a clause and the clause's numbers.** With no clause, the customer gets the
    fixed "not covered" reply; with numbers the clauses don't contain, the clauses are quoted word for word.
30. **Amounts above 10^15 are refused** as not a real card amount, and an unknown refund state is an error
    rather than silently ignored.
31. **Holiday table years.** Business-day clocks warn when they fall outside 2026-2027, the years
    `uae_holidays.json` covers.
32. **The model's transaction date is read back from the message.** `dates_mentioned` lists every date or range
    the message gives (ISO, day/month either way round, English or Arabic month names, weekdays, relative words,
    Western or Arabic digits). A model date outside them is dropped for the code's own reading.
33. **A written date far from the matched payment stops a "no".** If the customer wrote out a calendar date more
    than 14 days from the payment the code matched, a decline or closure becomes a question to the customer.
    Relative words are left out of this check because they often date something else ("refund promised last week").
34. **Clause support is checked in code (`agent/support.py`).** Sentence by sentence: content words, key words,
    negation (scoped to the words after it, and the yes/no of the clause sentence it restates) and numbers. It
    errs towards rejecting a good paraphrase rather than passing a wrong one. Applied to model policy answers and
    model-reworded letters.
35. **A model judge must cite the clause covering the most topics.** The keyword judge keeps its own tested rule.
36. **No local models.** Yash doesn't run Ollama or any local model (his rule, Dec 19). The Ollama backend and
    every setup step for it were removed; `keyword` is the default; `make_model` refuses an `ollama:` spec. A
    hosted model plugs in as `openai:MODEL@URL` once he picks one.
37. **Gemini Flash is the hosted model (Yash's pick, Dec 25).** `--model gemini` = `gemini-3.8-flash` through Google's
    OpenAI-compatible endpoint (`generativelanguage.googleapis.com/v1beta/openai`), so it reuses
    `OpenAICompatibleModel` with no new dependency. The key comes only from `GEMINI_API_KEY` or a git-ignored `.env`;
    real environment variables win over `.env`, and the key is never written to a file, log, report or error.
38. **Gemini settings.** Temperature is left at Google's default, because Google strongly advises that for Gemini 3
    models (lower values can loop); determinism comes from the code guards, not the sampler. Thinking is set to
    `reasoning_effort: low` to keep calls quick and inside free-tier token limits. If the server rejects an optional
    field (thinking level, JSON mode) with a 400, it is dropped once and the request is sent again without it.
39. **Free-tier limits.** A 429 or 5xx is retried up to 6 times, waiting what the server asks for (Retry-After header
    or Google's `retryDelay`), else 2, 4, 8 ... seconds, capped at 60. A daily-quota 429 is not retried. `--pace`
    spaces calls out. The eval counts model calls answered / failed / retried, because a failed call silently
    falls back to the keyword baseline for that step and would otherwise inflate a "model" score.

