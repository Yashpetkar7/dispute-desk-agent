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
7,375 generated cases across 20 property tests; the approval test alone plays 1,000 random sequences of up to
40 steps each. That is "checked against 7,375 generated inputs", not a proof.

| # | Rule | Enforced in | Property test |
|---|---|---|---|
| 1 | **Deadlines and amounts are computed in code, never by the model.** The model may only report amounts and card digits the customer actually wrote; a model-written letter or answer may not add a number. | `rules/deadlines.py` `compute_clocks`, `rules/money.py`, `agent/extract.py` `LLMExtractor._merge`, `agent/draft.py` `number_guard`, `agent/agent.py` `pick_policy_clauses` | `test_clocks_hold_their_promises`, `test_model_cannot_slip_in_amounts_or_card_digits`, `test_model_letters_cannot_add_numbers`, end-to-end |
| 2 | **No filing and no crediting without a named analyst's approval.** The agent can only ask. An approval is single use, matches its case and action, and needs a real name (not blank, not "agent"). | `mcp_servers/services.py` `request_approval`, `_use_approval`, `file_dispute`, `issue_provisional_credit`, `decide_approval` | `test_approval_gate` (state machine), end-to-end |
| 3 | **Every answer cites a clause that is really in the index and covers the question, or says the question is not covered.** A model answer with no clause, or with numbers the clause doesn't contain, is replaced by the clause quoted word for word. | `agent/agent.py` `pick_policy_clauses`, `agent/citations.py` | `test_answers_cite_a_real_clause_or_say_not_covered` |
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

- **The model's transaction date** is not checked against the message the way amounts and card digits are.
  Dates are written in too many ways for a simple check; a wrong date can only make a match "date matches"
  evidence, and declining still needs the deadline maths from code.
- **"The clause contains the claim"** is checked by topic coverage and by numbers, not by meaning. A model
  answer that misstates a clause in words without changing a number would pass. The auditor's replay of
  labelled questions is the backstop.
- **The Ollama model path** runs through the same guards, but only a scripted fake model was used here.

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
