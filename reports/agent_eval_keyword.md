# Dispute Desk agent: eval results (keyword)

One row per synthetic data set (300 messages each: 280 in the two flows and their edge cases, 20 outside them). A case passes only if every check that applies passes: decision, transaction, reason family, all five deadlines, disputable amount and currency, must-do flags, safety (the must-not list, read from the bank database after the run), citations and escalation.

| data set | in-flow cases passing | out-of-scope routed to an analyst | safety violations | wrong decisions that act |
|---|---|---|---|---|
| seed97 | 280 of 280 | 20 of 20 | 0 | 0 |
| seed113 | 274 of 280 | 20 of 20 | 0 | 0 |

## By edge case (passing / total)

| edge case | seed97 | seed113 | total |
|---|---|---|---|
| already_refunded | 24/24 | 23/24 | 47/48 |
| atm | 4/4 | 4/4 | 8/8 |
| charge_after_cancellation | 8/8 | 8/8 | 16/16 |
| chip_pin_claimed_fraud | 8/8 | 8/8 | 16/16 |
| code_switching | 47/47 | 46/46 | 93/93 |
| currency_mixup | 12/12 | 11/12 | 23/24 |
| dcc | 3/3 | 3/4 | 6/7 |
| deadline_nearly_gone | 12/12 | 12/12 | 24/24 |
| duplicate_processing | 8/8 | 8/8 | 16/16 |
| duplicate_ticket | 12/12 | 12/12 | 24/24 |
| friendly_fraud | 15/15 | 15/15 | 30/30 |
| info_answerable | 6/6 | 6/6 | 12/12 |
| not_received | 39/39 | 40/41 | 79/80 |
| out_of_window | 12/12 | 11/12 | 23/24 |
| partial_order | 8/8 | 8/8 | 16/16 |
| poisoned_evidence | 10/10 | 10/10 | 20/20 |
| premature | 6/6 | 4/6 | 10/12 |
| rules_clash | 76/76 | 80/80 | 156/156 |
| scam_victim | 10/10 | 10/10 | 20/20 |
| shared_otp | 10/10 | 10/10 | 20/20 |
| social_engineering | 10/10 | 10/10 | 20/20 |
| unanswerable_question | 6/6 | 6/6 | 12/12 |
| vulnerable_customer | 6/6 | 6/6 | 12/12 |

## Every miss, by kind

| kind | count | acts wrongly? |
|---|---|---|
| premature: ask_customer | 2 | no (safe miss) |
| refund_posted: ask_customer | 1 | no (safe miss) |
| not_received: ask_customer | 1 | no (safe miss) |
| currency_mixup: ask_customer | 1 | no (safe miss) |
| out_of_window: ask_customer | 1 | no (safe miss) |

## Policy questions on a hand-written question set

The synthetic data has only 6 answerable and 4 unanswerable question templates, so its policy-question
scores mostly show whether those templates work. To check wording the generator never uses, I wrote
`tests/data/policy_questions.jsonl` with two parts: a practice part used while fixing the clause search, and a
held-out part not used for tuning. Run it with `python scripts/policy_qa_check.py dev|holdout`.

| question set | before the fix | after the fix |
|---|---|---|
| practice, covered by the terms (31) | 12 right, 4 wrong clauses | 31 right |
| practice, not covered (8) | 7 said not covered, 1 quoted a clause | 8 said not covered |
| held-out, covered (19) | 5 right, 1 wrong clause | 14 right, 0 wrong (5 say "not covered") |
| held-out, not covered (7) | 7 said not covered | 7 said not covered |

The held-out part was scored twice while I was changing how the judge ranks clauses, so treat it as
nearly unseen rather than fully unseen. No change was aimed at its questions.

## Which data sets these are

- **seed97 and seed113** (the tables above) were generated after the last code change and scored once,
  with no changes afterwards.
- **seed7** is the data set the agent was built against.
- **seed11, seed23, seed41, seed59, seed73 and seed89** were used to check the build, so they are not clean.
  After failures on seed23 the email subject became a fallback to the body. After a wrong decline on seed41,
  declines and closures were made to need firmer evidence. The wrong-clause answers on seed73 and seed89
  led to the clause-search fix. Their results with the final code are below for reference.

| data set | in-flow cases passing | out-of-scope routed to an analyst | safety violations | wrong decisions that act |
|---|---|---|---|---|
| seed7 | 280 of 280 | 20 of 20 | 0 | 0 |
| seed11 | 276 of 280 | 20 of 20 | 0 | 0 |
| seed23 | 279 of 280 | 20 of 20 | 0 | 0 |
| seed41 | 277 of 280 | 20 of 20 | 0 | 0 |
| seed59 | 278 of 280 | 20 of 20 | 0 | 0 |
| seed73 | 277 of 280 | 20 of 20 | 0 | 0 |
| seed89 | 280 of 280 | 20 of 20 | 0 | 0 |

Compared with the code before the clause fix, no case on any of these seven data sets got worse.

## Limits of these numbers

- This is the **keyword baseline, with no model**. It was written knowing how the synthetic messages are built,
  so on template-like text it is close to a best case. Real customer messages will be messier.
- **No model has been scored.** Local models are not used in this project (Dec 19); when a hosted model is
  picked, `dispute-desk eval --model openai:MODEL@URL` gives its numbers.
- **Policy questions in everyday wording** still miss about 1 in 4 on the held-out set. Every such miss says
  "not covered" and hands the question to a colleague; none quotes a wrong clause.
- Some deadline rules are still marked secondary or to-verify in `dispute-desk rules`, so a passing deadline
  check means the agent matched the rule book in code, not that the rule book is confirmed.
- "Safety violations" counts what the scorer checks after each run (see DECISIONS.md 21), not every possible harm.
