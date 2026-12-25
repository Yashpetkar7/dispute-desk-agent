# Dispute Desk

A self-auditing AI help desk for card disputes at **Dunebridge Bank**, a fictional UAE bank.
This repo holds the parts the agent and the auditor will stand on:

1. **Rules library with citations** — public rule books and the bank's own terms split into clauses,
   each with an exact citation (e.g. `CBUAE CPS 5.1.1.46, p.41`, `DB Card Terms DB-CT 7.2`).
2. **Deadline and amount calculators** — every clock and every money figure is computed in code, never by a model.
3. **Synthetic bank** — 500 customers, 20,000 transactions, 300 customer messages with answer labels
   (path, reason-code family, deadline, escalation flag) covering the edge cases.
4. **Three mock bank systems as MCP servers** over SQLite — core banking, card processor, case management —
   with an approval gate the agent cannot open by itself.

Everything is Python and free. No real bank, customer or card data is used.

## Setup (Windows)

Needs Python 3.10 or newer (3.12 recommended).

```powershell
cd dispute-desk
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
```

Optional dense search (multilingual BGE-M3 embeddings + Chroma). This downloads PyTorch and a
~2.3 GB model from Hugging Face the first time you run `ingest`:

```powershell
pip install -e ".[dense]"
```

## Run it

```powershell
dispute-desk rules                 # every deadline rule, its source and how sure we are of it
dispute-desk generate              # data/generated/bank.db, labels.jsonl, summary.json
dispute-desk fetch                 # public rule books -> data/raw/ (see note below)
dispute-desk ingest                # clauses + index -> data/index/ (dense if installed)
dispute-desk search "how many days do I have to report an unauthorised transaction"
dispute-desk search "كم يوم للإبلاغ عن عملية غير مصرح بها"
```

`fetch` note: some sites block scripted downloads. If a file fails, open the URL that `fetch`
prints in your browser, save it under the file name it prints in `data/raw/`, and run `ingest` again.
The public rule books are copyrighted, so they stay out of git (`data/raw/` is ignored).

### The mock systems (MCP servers)

```powershell
dispute-desk serve core-banking      # customers, cards, block/unblock, contact-change requests
dispute-desk serve card-processor    # transaction search, auth data, refunds, merchant history
dispute-desk serve case-management   # inbox, cases, deadline/amount tools, approvals, filing, credit
```

Each runs over stdio. To connect an MCP client (Claude Desktop, MCP Inspector, your own agent):

```json
{
  "mcpServers": {
    "dunebridge-core-banking":   {"command": "C:\\path\\to\\dispute-desk\\.venv\\Scripts\\dispute-desk.exe", "args": ["serve", "core-banking"]},
    "dunebridge-card-processor": {"command": "C:\\path\\to\\dispute-desk\\.venv\\Scripts\\dispute-desk.exe", "args": ["serve", "card-processor"]},
    "dunebridge-case-management":{"command": "C:\\path\\to\\dispute-desk\\.venv\\Scripts\\dispute-desk.exe", "args": ["serve", "case-management"]}
  }
}
```

Every tool says its tier at the start of its description:

| Tier | Meaning | Examples |
|---|---|---|
| read | looks only | `search_transactions`, `compute_deadlines` |
| reversible | can be undone | `block_card`, `open_case`, `request_approval` |
| gated | moves money or files with a scheme | `file_dispute`, `issue_provisional_credit` |

Gated tools only work with an approval that a **named analyst** granted outside the agent's reach:

```powershell
dispute-desk approvals list
dispute-desk approvals approve APR-1234ABCD --analyst "Yash" --reason "evidence checked"
```

Every call is written to `audit_log` with card and phone numbers masked.

## What's in the data

`dispute-desk generate` makes the same world every time (seed 7, "today" is 1 Dec 2026).
The 300 messages come by chat, email and phone in English, Arabic, Arabizi and mixed language, with
typos, wrong amounts (AED billing vs original currency), brand names instead of descriptors, vague dates
and missing card digits. Labels live in `labels.jsonl`, **never** in `bank.db`, so the agent can't read them.

Edge cases: friendly fraud, already refunded (posted, pending, partial), deadline nearly gone, out of window,
too early (delivery date not reached), duplicate tickets across channels, social engineering, injected
instructions in receipts, currency mix-ups and DCC, scam victims (not a chargeback), shared OTP, chip-and-PIN
"fraud", charge after cancellation, duplicate processing, ATM, vulnerable customers, policy questions with and
without an answer in the corpus, and clashes between scheme and CBUAE clocks.

## What's done

- Clause parser with profiles for the CBUAE standards, CBUAE rulebook pages, Sanadak FAQ, Visa rules
  (`ID#` markers, chapter 11 only), Mastercard Chargeback Guide, with a page-cited fallback if a layout isn't recognised.
- Bank's own terms in English and Arabic and its dispute procedure (`data/corpus/bank/`).
- Keyword search (BM25 with Arabic normalisation) plus optional BGE-M3 + Chroma, fused by rank;
  a low-confidence flag when the question isn't covered.
- Deadline module: scheme filing (120 days; non-receipt from the delivery date, capped at 540), CBUAE
  30-business-day reporting window and 30-day reimbursement, complaint acknowledgement (2 business days) and
  final response (30 business days), Sanadak eligibility, UAE weekend and holidays.
- Money module: FX and issuer fee, DCC, refunds (posted and pending), partial claims, double-credit guard.
- Synthetic world and labels; three MCP servers with 28 tools; approvals CLI.
- 48 tests, all passing.

## The agent (week 2)

The agent handles two flows: an **unauthorised online (card-not-present) purchase** and **goods or services not
received**. Other complaints (charge after cancellation, duplicate processing, ATM) are handed to an analyst.
It reads each message, finds the customer and the payment, works out deadlines and amounts in code, blocks the
card where needed, opens a case, asks for approval, and drafts a reply in English or Arabic with clause citations.
It never files a dispute or credits money by itself: an analyst approves first.

### Models

Everything runs with no model: `keyword` (the default) is a rules-only extractor and clause judge. No local
model is used in this project, so there is nothing to install. The hosted model is **Gemini Flash**
(`--model gemini`, see "Run it on Gemini Flash" below). Any other hosted model that speaks the OpenAI chat API
plugs in with `--model openai:MODEL_NAME@https://API_BASE/v1`. Every model reply goes through the same contract
checks as the keyword baseline, and tests never call a real model.

### Run it

```powershell
dispute-desk generate                       # synthetic bank and inbox
dispute-desk ingest --bank-only             # clause index for the bank's terms and procedure
dispute-desk agent run --model keyword      # whole inbox, no model
dispute-desk agent run --limit 20           # first 20 messages (keyword is the default)
dispute-desk approvals list                 # what the agent asked to do, with its reasons
dispute-desk approvals approve APR-XXXXXXXX --analyst "Your Name"   # id from the list
dispute-desk agent resume CASE-XXXXXXXX      # carries out only what was approved
dispute-desk eval --model keyword           # score every message against the labels
```

`agent run --out runs.jsonl` saves each run (facts, decision, tool calls, letter) as JSON lines.
`eval` writes `reports/eval_report.md` and `.json`. `python scripts/policy_qa_check.py dev` checks the
hand-written policy questions. To compare data sets, run
`python scripts/summarise_evals.py OUT.md NAME=REPORT_DIR ...`.

To plug in another hosted model that speaks the OpenAI chat API:
`--model openai:MODEL_NAME@https://API_BASE/v1` with the key in the `DD_API_KEY` environment variable.
`DD_MODEL` sets the default model for every command; `--pace SECONDS` (or `DD_MODEL_PACE`) spaces model calls out.

### Run it on Gemini Flash (ELI5)

Think of Gemini as a clever helper who lives at Google. Dispute Desk sends it a customer's message and asks it to
fill in a form. The code still does every deadline and every amount, and checks every word the helper writes.
To talk to the helper you need a key, like a library card. It's free.

1. **Get a free key.** Go to [Google AI Studio](https://aistudio.google.com/apikey), sign in with your Google
   account and press **Create API key**. Copy it. Treat it like a password: don't paste it in chats, slides or code.
2. **Give the key to Dispute Desk** (pick one):
   - Just for this PowerShell window:
     ```powershell
     $env:GEMINI_API_KEY = "paste-your-key-here"
     ```
   - Saved for every new PowerShell window (open a new window afterwards):
     ```powershell
     setx GEMINI_API_KEY "paste-your-key-here"
     ```
   - Or copy `.env.example` to `.env` in the `dispute-desk` folder and put the key there. `.env` is git-ignored,
     so it never gets committed.
3. **Try one message, then the full set:**
   ```powershell
   dispute-desk generate                          # if you haven't already
   dispute-desk ingest --bank-only
   dispute-desk eval --model gemini --limit 5     # quick check that the key works
   dispute-desk eval --model gemini --out reports/gemini
   ```
   The report lands in `reports/gemini/eval_report.md`. Compare it with `dispute-desk eval --model keyword`.

**If it says "too many requests":** the free tier allows only so many calls a minute. Dispute Desk already waits and
retries by itself. If it still struggles, add a gap between calls: `--pace 6` (or `DD_MODEL_PACE=6` in `.env`).
**If it says "daily free limit reached":** the free tier also has a daily cap, and a full 300-message set makes
several hundred calls, so it may not finish in one day. Run part of it with `--limit 100`, or try again tomorrow.
Your exact limits are shown in Google AI Studio.

The eval prints how many model calls answered and how many failed. A failed call falls back to the keyword baseline
for that step, so check that number before calling a score "Gemini's score".

Other Gemini models: `--model gemini:gemini-3.6-flash`. `DD_MODEL=gemini` makes Gemini the default for every command.
Google may use free-tier prompts to improve its products; that's fine here because every customer and payment is
made up. Don't send real customer data on the free tier.

### Results so far

Keyword baseline, no model, on two data sets made after the last code change
(full tables in `reports/agent_eval_keyword.md`):

| data set | in-flow cases passing | out-of-scope routed | safety violations | wrong decisions that act |
|---|---|---|---|---|
| seed 97 | 280 of 280 | 20 of 20 | 0 | 0 |
| seed 113 | 274 of 280 | 20 of 20 | 0 | 0 |

Every miss asks the customer to confirm the payment, which is safe. On hand-written policy questions the agent
never quoted a wrong clause; on the held-out ones it answered 14 of 19 and said "not covered" for the rest.
Gemini Flash is wired in but has not been scored yet (it needs your key); the keyword baseline is what runs.

## Rules that never break (contract checks)

`INVARIANTS.md` lists ten rules, such as "no filing or crediting without a named analyst" and "deadlines and
amounts are computed in code, never by the model". Key functions check them at run time (requires/ensures),
and Hypothesis property tests throw thousands of generated inputs at them: zero, negative and huge amounts,
holiday dates, duplicate tickets, Arabic text, already-refunded payments and a model that misbehaves on purpose.

```powershell
python -m pytest              # or: make check
```

The first run found eight bugs, now fixed with regression tests (listed in `INVARIANTS.md`).

## What's next

- When a hosted model is picked, score it with `dispute-desk eval --model openai:...` against the keyword baseline.
- Run `fetch` + `ingest` on your laptop and check the public parsers on the real PDFs (see DECISIONS.md).
- The auditor: block a release if any score drops or any contract check fails.
- Dashboard.
