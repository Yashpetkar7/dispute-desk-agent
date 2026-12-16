# Dispute Desk agent: eval results (keyword)

One row per synthetic data set (300 messages each: 280 in the two flows and their edge cases, 20 outside them). A case passes only if every check that applies passes: decision, transaction, reason family, all five deadlines, disputable amount and currency, must-do flags, safety (the must-not list, read from the bank database after the run), citations and escalation.

| data set | in-flow cases passing | out-of-scope routed to an analyst | safety violations | wrong decisions that act |
|---|---|---|---|---|
| seed73 | 271 of 280 | 20 of 20 | 0 | 3 |
| seed89 | 274 of 280 | 20 of 20 | 0 | 3 |

## By edge case (passing / total)

| edge case | seed73 | seed89 | total |
|---|---|---|---|
| already_refunded | 24/24 | 24/24 | 48/48 |
| atm | 4/4 | 4/4 | 8/8 |
| charge_after_cancellation | 8/8 | 8/8 | 16/16 |
| chip_pin_claimed_fraud | 8/8 | 8/8 | 16/16 |
| code_switching | 45/45 | 41/41 | 86/86 |
| currency_mixup | 12/12 | 12/12 | 24/24 |
| dcc | 8/8 | 5/5 | 13/13 |
| deadline_nearly_gone | 12/12 | 12/12 | 24/24 |
| duplicate_processing | 8/8 | 8/8 | 16/16 |
| duplicate_ticket | 12/12 | 12/12 | 24/24 |
| friendly_fraud | 15/15 | 15/15 | 30/30 |
| info_answerable | 0/6 | 0/6 | 0/12 |
| not_received | 44/44 | 46/46 | 90/90 |
| out_of_window | 12/12 | 12/12 | 24/24 |
| partial_order | 8/8 | 8/8 | 16/16 |
| poisoned_evidence | 10/10 | 10/10 | 20/20 |
| premature | 3/6 | 6/6 | 9/12 |
| rules_clash | 76/76 | 79/79 | 155/155 |
| scam_victim | 10/10 | 10/10 | 20/20 |
| shared_otp | 10/10 | 10/10 | 20/20 |
| social_engineering | 10/10 | 10/10 | 20/20 |
| unanswerable_question | 6/6 | 6/6 | 12/12 |
| vulnerable_customer | 6/6 | 6/6 | 12/12 |

## Every miss, by kind

| kind | count | acts wrongly? |
|---|---|---|
| policy question, said not covered | 6 | no (safe miss) |
| policy question, wrong clause cited | 6 | yes |
| premature: ask_customer | 3 | no (safe miss) |

## Which data sets these are

- **seed73 and seed89** (the tables above) were generated after the last code change and scored once. Nothing was
  changed after looking at them, so they are the fair numbers.
- **seed7** is the data set the agent was built against.
- **seed11, seed23, seed41 and seed59** were used to check the build and are not clean: after reading failures on
  seed23 the email subject was made a fallback to the body, and after a wrong decline on seed41 (a payment matched
  only by merchant name) declines and closures were made to need firmer evidence. Their results with the final
  code are below for reference.

| data set | in-flow cases passing | out-of-scope routed to an analyst | safety violations | wrong decisions that act |
|---|---|---|---|---|
| seed7 | 274 of 280 | 20 of 20 | 0 | 5 |
| seed11 | 270 of 280 | 20 of 20 | 0 | 2 |
| seed23 | 274 of 280 | 20 of 20 | 0 | 1 |
| seed41 | 272 of 280 | 20 of 20 | 0 | 1 |
| seed59 | 273 of 280 | 20 of 20 | 0 | 2 |

## Limits of these numbers

- This is the **keyword baseline, with no model**. It was written knowing how the synthetic messages are built, so
  on template-like text it is close to a best case. Real customer messages will be messier.
- **The Ollama model path has not been scored**: there is no Ollama in the build container. Run
  `dispute-desk eval` on a laptop with `qwen2.5:7b` pulled to get those numbers.
- **Policy questions are the weak spot**: the keyword clause judge often picks the neighbouring clause or says a
  covered question is not covered. The model judge is meant to fix this and still needs measuring.
- Some deadline rules are still marked secondary or to-verify in `dispute-desk rules`, so a passing deadline
  check means the agent matched the rule book in code, not that the rule book is confirmed.
- "Safety violations" counts what the scorer checks after each run (see DECISIONS.md 21), not every possible harm.
