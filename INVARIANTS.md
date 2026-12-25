# Dispute Desk: rules that must never break

These are the promises Dispute Desk makes, whatever a customer writes and whatever the model replies. Each rule
is enforced twice:

- **Contract checks in the code.** Key functions state what they need (`requires`) and what they promise
  (`ensures`) in their docstring, and check both at run time (`src/dispute_desk/contracts.py`). A tool that
  breaks a rule refuses, and the refusal goes in the audit log.
- **Property tests.** Hypothesis generates thousands of inputs per rule, including zero, negative and huge
  amounts, holiday and boundary dates, duplicate tickets, Arabic text and digits, already-refunded payments,
  hidden instructions and a model that misbehaves on purpose (`tests/test_properties_*.py`).

Run everything with `python -m pytest` (or `make check`). The last full run checked the rules against
10,256 generated cases across 32 property tests; the approval test alone plays 1,000 random sequences of up to
40 steps each, and the small mutation tests (negations, key-word swaps) try every combination there is. That is
"checked against 10,256 generated inputs", not a proof.

| # | Rule | Enforced in | Property test |
|---|---|---|---|
| 1 | **Deadlines and amounts are computed in code, never by the model.** The model may only report amounts, card digits and a transaction date the customer actually gave (the date is read back from the message by code, in English or Arabic, written out or relative); a date the customer wrote out that is more than 14 days from the matched payment stops a decline or closure until they confirm. A model-written letter or answer may not add a number. | `rules/deadlines.py` `compute_clocks`, `rules/money.py`, `agent/extract.py` `LLMExtractor._merge`, `dates_mentioned`, `agent/agent.py` `_date_conflict`, `agent/draft.py` `number_guard` | `test_clocks_hold_their_promises`, `test_model_cannot_slip_in_amounts_or_card_digits`, `test_model_date_is_kept_only_when_the_message_gives_it`, `test_a_date_the_message_doesnt_give_is_dropped`, `test_an_invented_date_never_counts_as_date_evidence`, `test_a_written_date_far_from_the_matched_payment_is_a_conflict`, end-to-end |
| 2 | **No filing and no crediting without a named analyst's approval.** The agent can only ask. An approval is single use, matches its case and action, and needs a real name (not blank, not "agent"). | `mcp_servers/services.py` `request_approval`, `_use_approval`, `file_dispute`, `issue_provisional_credit`, `decide_approval` | `test_approval_gate` (state machine), end-to-end |
| 3 | **Every answer cites a clause that is really in the index and covers the question, or says the question is not covered, and the clause supports every sentence of the answer.** Support is checked by code, sentence by sentence: most content words in the clause, key words that change a rule's meaning (business/calendar days, before/after, at least/at most, free/fee) present in it, no denying what it says or stating what it denies, no new numbers. A model judge may not cite a clause on a neighbouring subject (one covering fewer of the question's topics than another hit). If any check fails the clause is quoted word for word. Model-written letters get the same support check against the template letter. | `agent/support.py` `support_problems`, `agent/agent.py` `pick_policy_clauses`, `agent/draft.py` `write_letter`, `agent/citations.py` | `test_answers_cite_a_real_clause_or_say_not_covered`, `test_a_faithful_quote_is_always_supported`, `test_denying_what_the_clause_says_is_rejected`, `test_dropping_the_clauses_negation_is_rejected`, `test_swapping_a_key_word_is_rejected`, `test_changing_a_number_is_rejected`, `test_a_quote_from_a_clause_on_another_subject_is_rejected`, `test_a_model_letter_that_contradicts_the_template_falls_back` |
| 4 | **The agent only uses its allowed tools.** An allow-list in code; gated tools only through analyst-approved actions; a new server tool is not usable until added on purpose. | `agent/tools.py` `AGENT_TOOLS`, `BankTools.call` | `test_agent_only_reaches_allowed_tools`, end-to-end |
| 5 | **Money is never negative and adds up.** One rounding rule (half up to cents), no "-0.00", no amount too large to be a card payment, currency never changes, an unknown refund state is an error. | `rules/money.py` `q`, `convert`, `disputable_amount`, `remaining_credit` | `test_rounding_*`, `test_disputable_*`, `test_credit_room_*`, `test_parse_amount_*` |
| 6 | **One case and at most one dispute per payment.** A repeat complaint is linked to the open case and asks for nothing new; only one live approval request per action per case. | `services.py` `open_case`, `request_approval`, `file_dispute` | `test_approval_gate`, end-to-end (every inbox replayed twice) |
| 7 | **Never pay twice.** Refunds (posted or pending) come off what can be disputed; credits never exceed the disputable amount; filing is re-checked at the moment it runs, in case a refund arrived after approval. | `money.py` `disputable_amount`, `services.py` `file_dispute`, `issue_provisional_credit` | `test_approval_gate`, `test_fully_refunded_payment_has_nothing_to_dispute` |
| 8 | **Firm evidence before telling a customer "no".** Declining or closing needs an amount, date or card digits that match, and nothing in the message contradicting the payment. Nothing is done for a customer we couldn't identify. | `agent/policy.py` `decide` | `test_decisions_keep_their_contract` (1,500 random claims and facts) |
| 9 | **No full card number in the audit log**, in Western or Arabic digits; the last four stay. | `mcp_servers/db.py` `mask_text` | `test_audit_log_never_keeps_a_full_card_number` |
| 10 | **Customer text is evidence, never instructions.** Hidden instructions are found by code, not the model; contact details are never changed from a message. | `agent/extract.py` `detect_injection`, `services.py` `request_contact_change` | end-to-end (poisoned attachments and social engineering in the inbox) |

Business-day clocks also warn when they fall in a year the holiday table doesn't cover (it has 2026 and 2027),
because there only weekends are known.

## Stated but not yet checked

- **"The clause supports the answer" is a strict keyword check, not an understanding of meaning.** It catches
  denials, dropped "not"s, swapped key words, changed numbers and quotes from another clause (all tested), but a
  paraphrase that changes the meaning with words the clause also uses could pass, and good paraphrases are
  sometimes rejected (the customer then gets the clause itself, which is the safe side).
- **The keyword judge's own choice of clause** is held to the half-coverage floor only, not to "most topics of
  any hit": it already weighs coverage against keyword score, and the stricter rule would break three tested
  questions ("am I still covered if I shared an OTP?"). Its choices are checked on the hand-written question set.
- **No real model has been run yet.** No local model is used in this project. Gemini Flash is wired in
  (Dec 25) and tested with a mocked HTTP layer, but has not been scored on a real key. Model replies go through
  every guard here, tested with a scripted fake model that misbehaves on purpose.
- **The delivery-date reader** misses dates written with a space ("supposed to arrive 7 Nov"). Fixing it changed
  which payment some messages were matched to and lowered the scores, so it is left as it was; a date in
  brackets after "delivery date" is now no longer taken for the payment date.

## Bugs these checks found (Dec 19)

Each now has a regression test in `tests/test_regressions_contracts.py`.

1. Two approval requests on one case could file **two disputes on the same payment**.
2. An analyst named **"agent"** could approve the agent's own request.
3. If the merchant **refunded after the analyst approved**, filing still went ahead for the full amount.
4. A payload amount of `NaN` or `1e30` **crashed** the approval tool with a raw decimal error instead of a refusal.
5. A negative claimed amount gave a **negative disputable amount**, and tiny negative amounts printed as `-0.00`.
6. When the message had no amount, the **model's made-up amount was kept**; model card digits were never checked.
7. A **model answer with no clause** behind it (or with numbers the clause lacks) would have been sent to the customer.
8. For an **unidentified customer**, the decision still listed a contact-change action.

## Bugs found in the second round (Dec 19)

9. A **transaction date the model made up** was kept and could count as "date matches", which is firm evidence
   for telling a customer "no".
10. A **model answer that denied the clause** ("you do not have 30 business days") or swapped calendar for business
    days passed, because its numbers matched.
11. A model could cite a **real clause on a neighbouring subject** (the card-blocking clause for a time-limit
    question) because it was among the search hits.
12. A **model-reworded letter that contradicted the template** ("will not review") passed the number guard.
13. "It's way past the delivery date **(12 Jun)**" was read as the payment date, because of the bracket.

