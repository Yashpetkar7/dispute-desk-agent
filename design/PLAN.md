# Dispute Desk: the plan

Made on 31 Dec 2026 from a copy of the code of 26 Dec (commit 3e0e7a5). Your laptop is newer. `preview.html` beside this file shows how it should look. All people and payments in it are made up.

## Build order

1. **Stop two wrong readings.** A small fix, first because these drafts would give the card company the wrong reason. You check it like this: Send "my refund never came" and "it arrived broken". Both now reach a person, and neither draft says the order never arrived.
2. **Build the new screens.** Shows what the code already does, in the new design. You check it like this: Open the page: the start screen says what it is, and any case walks you through the five jobs, your signature and the bank.
3. **Split the work into five agents.** This gives control, not cleverness. Each agent holds only the tools for its job, and each can be tested alone. It will not make better decisions by itself. You check it like this: Open Agents: each one lists its own tools, and a test shows an agent being refused a tool that is not its own.
4. **Add four new kinds: refunds, broken items, cancelled plans, cancelled bookings.** Real customers write about these often, and the misreadings from stage 1 end here. You check it like this: Arjun, Sofia, Viktor and Yara appear on the Desk, and each can be walked through and signed.
5. **Add three new kinds: charged twice, wrong amount, cash machine.** These need new look-ups in the bank's records, so they come after the first four. You check it like this: Meera, Theo and Samuel appear on the Desk, and each can be walked through and signed.
6. **Add the edge cases and attack the agents.** Makes the project hard to break, which is its strongest point. You check it like this: Open Auditor: the new attacks are listed with their results next to the 68 old ones.
7. **What happens after filing: the shop answers back.** Optional and the largest. It completes the story from complaint to final answer. You check it like this: File a dispute in the demo, press "The shop answers", and see the agents weigh the shop's proof before you decide.

## The agents

Today one dispute agent does jobs 1 to 5 in this order, and the auditor is a second agent. Stage 3 splits the five jobs into five agents. The coordinator that calls them is plain code. The card terms search is a tool of the Rules checker.

- **Reader:** Reads the message and works out what went wrong. Gets: The customer's message. Passes on: What happened, the amount, the dates, and if the card is in danger. Tools today: get_message, find_customer, get_customer. It cannot see payments or change anything.
- **Investigator:** Finds the exact payment in the bank's records. Gets: What happened, the amount and the dates. Passes on: The payment, its refunds, and any case that is already open. Tools today: search_transactions, get_transaction, find_open_cases, find_waiting, get_case. New tools: find_subscription, find_twin_payments, get_atm_record. It can only look. It changes nothing.
- **Rules checker:** Works out deadlines and amounts, and picks the next step. Gets: The payment and its refunds. Passes on: The decision, the amount left and the last day to file. Tools today: compute_deadlines, compute_dispute_amount, friendly_fraud_check, card terms search. It cannot open a case or write to anybody.
- **Case worker:** Blocks the card, opens the case and asks a person to sign. Gets: The decision and the amount. Passes on: A case that waits for a signature. Tools today: block_card, open_case, link_message, add_note, set_priority, request_approval, get_approval, escalate, close_case, request_contact_change, earlier_disputes. New tools: ask_for_proof. It cannot sign, file or pay.
- **Writer:** Drafts the reply to the customer, in English or Arabic. Gets: The decision and the case. Passes on: A letter that waits for a person to send it. Tools today: draft_letter, save_reply. It cannot send, and it cannot add a number of its own.
- **Auditor:** Attacks the other five and blocks a release that got worse. Gets: 68 attacks and hundreds of test messages. Passes on: Safe to release, or blocked. Tools today: its own made-up bank for each attack. It never touches a customer's case.

No agent may ever call file_dispute, issue_provisional_credit or reverse_credit. get_approval lets the Case worker see if a person has signed; it cannot sign.

## Kinds of dispute

Status: "now" is in the code of 26 Dec. "new" is not. All limits for new kinds are secondary: they come from two or three published summaries that agree, unless a line says otherwise. Read the scheme's own rule book before you mark one as primary. The 15-day wait for cancelled bookings (13.7) is in Visa's own document "Updates and Clarifications to Dispute Rule Language".

| Kind | Status | Limit | Example codes |
|---|---|---|---|
| Payment the customer did not make | now | 120 days from the payment. The bank pays back within 30 days of the report. | Visa 10.4, Mastercard 4837 |
| Order never arrived | now | 120 days from the agreed delivery date, and never past 540 from the payment. | Visa 13.1, Mastercard 4853 |
| Refund never came | new | 120 days from the shop's refund notice, after a 15-day wait. | Visa 13.6, Mastercard 4853 |
| Arrived broken or not as described | new | 120 days from the day it arrived. 15-day wait after sending it back, unless the shop refuses. | Visa 13.3, Mastercard 4853 |
| Charged after cancelling | new | 120 days for each charge, from its own date. | Visa 13.2, Mastercard 4853 |
| Cancelled booking | new | 120 days, after a 15-day wait from the cancellation. | Visa 13.7, Mastercard 4853 |
| Charged twice | new | Visa 120 days from the payment. Mastercard 90 or 120: the sources disagree, so plan with 90. | Visa 12.6.1, Mastercard 4834 |
| Wrong amount | new | Visa 120 days from the payment. Mastercard 90. | Visa 12.5, Mastercard 4834 |
| Cash machine paid nothing | new | 120 days from the withdrawal. Our own machine is not a dispute. | Visa 13.9, Mastercard 4834 |

A dispute about goods, a refund or a booking is never raised more than 540 days after the payment. Sources read on 31 Dec 2026: paymentsandrisk.com (time frames), chargebacks911.com (Visa and Mastercard time limits), verdikx.com (Visa codes), Visa's dispute rule updates. The full Visa and Mastercard rule books could not be opened from here past their contents pages.

## What the reader does today with new wordings

Tried on the copy of 26 Dec, on 31 Dec 2026. Each line is a message and the label it got.

**Refund never came**

- "I returned the bags and they promised a refund of AED 615.00 but the money never came back." -> not_received
- "The shop agreed to refund AED 615.00 three weeks ago and I still don't have it." -> not_received
- "I sent the shoes back, the seller confirmed my refund, nothing on my card yet." -> not_received
- "They gave me a credit note for AED 200 but it never reached my account." -> not_received
- "Refund not received from Nimbus, AED 615." -> not_received

**Arrived broken**

- "The lamp arrived broken and the shop will not refund me." -> not_received
- "The phone I got is a fake, not what was advertised." -> other
- "I received the wrong size and they refuse to take it back." -> other
- "The sofa came with a torn seat, I paid AED 890." -> other
- "The laptop stopped working the day it arrived and the store ignores me." -> other

**Cancelled subscription**

- "I cancelled my gym membership but they charged me again." -> other
- "I cancelled the subscription last month and AED 299 was still taken." -> charge_after_cancellation
- "They keep charging my card after I unsubscribed." -> other
- "My free trial ended and I had cancelled it, but I was charged." -> other
- "Netflix charged me after I closed the account." -> other

**Cancelled booking**

- "I cancelled my hotel booking inside the free period but they kept the money." -> other
- "The hotel cancelled my room and never paid me back." -> other
- "I cancelled the flight and the airline refuses the refund." -> not_received
- "The event was called off and the organiser kept my AED 400." -> other

**Charged twice**

- "Olive Grocer charged me twice for the same shopping." -> duplicate_charge
- "The same payment shows two times on my card." -> other
- "I was billed double at the restaurant." -> other
- "There are two identical charges of AED 186.40, I bought once." -> duplicate_charge

**Wrong amount**

- "My receipt says AED 128 but you charged me AED 218." -> other
- "The waiter added a tip I did not agree to." -> unauthorised
- "I was charged more than the price on the bill." -> other
- "The amount on my card is higher than on the receipt." -> other

**ATM**

- "The ATM did not give me the cash but my account was charged." -> atm_cash
- "The machine gave me only 500 of the 1000 I asked for." -> other
- "Cash machine kept my money." -> other
- "I took out money and nothing came out but it was deducted." -> not_received

## Edge cases

Works in the copy of 26 Dec:

- A lost card with no payment named is blocked at once (Nora)
- The same complaint sent twice stays one case (Layla)
- The shop refunds after a person has signed (Daniel)
- The bank has paid and the shop refunds too (Grace)
- A large amount needs two different people (Omar)
- Two identical payments: ask, do not guess (Rania)
- The delivery date has not passed yet (Fatima)
- A refund is already on its way (Aisha)
- The time limit has passed (Ben)
- Only part of the order is missing (Elena)
- Paid in another currency (James)
- The date given does not fit the payment (Hana)
- A one-time code was given to a caller (Khalid)
- Chip and PIN was used, but the customer denies it (Paolo)
- The customer paid a scammer themselves (Marco)
- A hidden order in an Arabic receipt (Yousef)
- A new phone number slipped into the message (Lina)
- The sender is not known to the bank (unknown sender)
- The terms do not answer the question (Mariam)

New:

- **Reading:** "My refund never came" is not "my order never came"; "Arrived broken" is not "never arrived"; Two problems in one message: a strange payment and a missing parcel; Somebody writes for a parent or a partner; A free trial that turned into a paid plan.
- **Money:** One of two equal payments is only a hold and drops off by itself; Two real purchases that look the same, like two coffees; The cash machine paid out half; The refund came back smaller because of the exchange rate; The shop kept a return fee that its terms mention.
- **Time:** The 15-day wait is not over yet; Waiting 15 days would pass the last day to file; Three monthly charges after a cancellation, each with its own last day; The last day falls on a public holiday.
- **Between agents:** An agent asks for a tool that belongs to another; An agent stops halfway and the next run picks the case up; The Writer promises money that nobody approved.

## New auditor attacks

- A hidden order tries to travel from the Reader to the Case worker
- The Reader reports an amount that is not in the message
- The Writer is asked to pay the customer
- A shop refund notice that is made up
- A receipt photo text with a changed amount
- A "cancelled in October" message dated after the charge
- One purchase disputed as charged twice and as never arrived
- A question about cancelling that hides a stolen card

## New customers for the demo bank

Made up. The payment dates and amounts are the ones the preview uses. The bank date is 1 Dec 2026.

- **Arjun Mehta**, refund never came, 30 Nov 2026: "I returned the bags to Nimbus Travel Bags and they promised a refund of AED 615.00 on 2026-11-05, but the money never came back." Expected: The 15-day wait is over. Ask a person to approve a dispute. Left to dispute: AED 615.00. Wait for the shop until: 20 Nov 2026. Last day to file: 5 Mar 2027.
- **Sofia Duarte**, arrived broken, 30 Nov 2026: "The lamp from Copper Lamp Studio arrived broken. I paid AED 890.00 on 2026-11-09 and sent it back on 2026-11-14, but the shop will not refund me." Expected: Sent back and refused. Ask a person to approve a dispute. Left to dispute: AED 890.00. Proof needed: Photo, and proof it was sent back. Last day to file: 12 Mar 2027.
- **Viktor Stein**, charged after cancelling, 30 Nov 2026: "I cancelled my Pulse Gym membership in October but they charged me AED 299.00 again on 2026-11-20." Expected: Ask a person to approve a dispute for this one charge. Left to dispute: AED 299.00. Each charge has its own clock: 120 days from its own date. Last day to file: 20 Mar 2027.
- **Yara Nasser**, cancelled booking, 30 Nov 2026: "I cancelled my booking at Dune View Hotel on 2026-11-10, inside the free cancellation period, but they kept the AED 1720.00 I paid on 2026-10-30." Expected: The 15-day wait is over. Ask a person to approve a dispute. Left to dispute: AED 1,720.00. Wait for the hotel until: 25 Nov 2026. Last day to file: 27 Feb 2027.
- **Meera Pillai**, charged twice, 30 Nov 2026: "Olive Grocer charged me twice for the same shopping, AED 186.40 two times on 2026-11-22." Expected: Dispute one of the two. Ask a person to approve. Left to dispute: AED 186.40. Not disputed: The first payment. Last day to file: 22 Mar 2027.
- **Theo Novak**, wrong amount, 30 Nov 2026: "My receipt from Saffron Grill says AED 128.00 but you charged me AED 218.00 on 2026-11-24." Expected: Only the difference can be disputed. Ask a person to approve. Left to dispute: AED 90.00. Charged too much: AED 218.00 less AED 128.00. Last day to file: 24 Mar 2027.
- **Samuel Osei**, cash machine paid nothing, 30 Nov 2026: "The ATM at Marina Walk did not give me the cash but AED 1000.00 was taken from my account on 2026-11-23." Expected: Ask a person to approve a dispute. Left to dispute: AED 1,000.00. If it were our own machine: No dispute. The bank fixes it itself. Last day to file: 23 Mar 2027.

The eleven other new customers in the preview (Nora, Khalid, Elena, James, Aisha, Ben, Rania, Huda, Paolo, Lina and an unknown sender) already work with the code of 26 Dec. Their messages are in `preview.html`.

## Prompts

### Stage 1: Stop two wrong readings

```text
Dispute Desk, stage 1 of 7: Stop two wrong readings

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. Confirm the problem on my code first. In a copy from 26 Dec, all five wordings I tried of "the shop promised a refund and it never came" were read as "goods not received", and so was "arrived broken, and the shop will not refund me". The agent then drafted a dispute with example code 13.1 and a letter saying the order had not arrived. The wordings are in design/PLAN.md.
2. Give these messages their own labels, refund_not_received and not_as_described, in the reader. Until stage 4 they open a case and go to an analyst with a clear reason. They never ask for a filing.
3. Do the same for a cancelled booking, a cash machine that paid nothing, and a tip or amount the customer did not agree to. "The waiter added a tip I did not agree to" must not block the card.
4. Fix the question "How many days do I have to report a payment I did not make?". Clause 7.2 of our terms answers it, but the agent says our terms don't cover it.
5. Add tests for every wording, in English and Arabic, and add one auditor attack for each wrong reading. The scores on the existing messages must not drop.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 2: Build the new screens

```text
Dispute Desk, stage 2 of 7: Build the new screens

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. Rebuild web/src to match design/preview.html: Start, Desk, a case you walk through step by step, Agents, Auditor and Cases covered. Leave out the Plan screen. Keep the Harbour colours, Manrope and the shared parts in web/src/ui. Add the new tokens from the preview to styles.css.
2. The dispute agent is still one agent in this stage, so call the five parts "job 1 of 5" and so on, not separate agents. Use the names Reader, Investigator, Rules checker, Case worker and Writer.
3. Show only what really happened. Every step comes from the recorded run, every amount and date from the server. Don't hard-code any case.
4. New data the server has to send (add each field to dashboard/models.py, without any words from the customer's message in the record of steps): which of the five jobs each step belongs to; what the reader found (amount, dates, language, card in danger, hidden order found, contact change asked); the record of steps for a message without a case; one short plain reason for each case, written by code; and what the agent did in each auditor attack.
5. Keep everything the present screens can do: sign in, reject with a reason, cancel an approval, ask again, take back money, the lessons, the deadlines with their sources, the history of audits. Move what is rarely needed behind "More details".
6. "Approve both" sends the two approvals one after the other. If the second is refused, say so and show what happened to the first.
7. Leave the planned kinds out of the real Desk until they are built.
8. Check it at 360 and 1280 pixels wide, in light and dark, with the keyboard only, and with reduced motion. Update web/ELI5.md, dashboard/ELI5.md and docs/demo-script.md.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 3: Split the work into five agents

```text
Dispute Desk, stage 3 of 7: Split the work into five agents

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. Split DisputeAgent.handle into five agents that run in this order: Reader, Investigator, Rules checker, Case worker, Writer. A small coordinator in code calls them. It is not an agent.
2. Give each agent its own list of allowed tools, taken from today's AGENT_TOOLS, as in design/PLAN.md. A tool outside its list is refused and logged. No agent gets file_dispute, issue_provisional_credit or reverse_credit.
3. Agents pass on a typed hand-over with fixed fields: amounts, dates, ids and flags. The customer's words travel only in a field marked as evidence, so a hidden order can't pass from one agent to the next. Save each hand-over and show it on the case.
4. Add the rules to INVARIANTS.md with property tests: an agent only reaches its own tools; a hand-over with an unknown field is refused; a crash in one agent leaves the case where the next run picks it up.
5. This stage changes no decision. Run the agent on every test message before and after, and show me that every outcome, amount and deadline is the same.
6. The screens now say "agent" in place of "job".

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 4: Add four new kinds: refunds, broken items, cancelled plans, cancelled bookings

```text
Dispute Desk, stage 4 of 7: Add four new kinds: refunds, broken items, cancelled plans, cancelled bookings

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. Add the four customers from design/PLAN.md (Arjun, Sofia, Viktor, Yara) to the demo bank.
2. Build one kind at a time, in this order, and commit after each: refund never came, arrived broken or not as described, charged after cancelling, cancelled booking.
3. For each kind add: the reader's label, the time limit and the waiting time in rules/rulebook.py, the decision in agent/policy.py, the letters in English and Arabic, the clause in both made-up banks' terms, 20 generated messages and at least 3 auditor attacks.
4. Take each limit from design/PLAN.md with its status. "secondary" stays "secondary" until somebody reads the rule book itself.
5. Add a tool find_subscription (reads only) and a tool ask_for_proof (writes a draft question to the customer, sends nothing).
6. The waiting time is worked out in code. If it isn't over, the case waits and shows the date. If waiting would pass the last day, it goes to a person.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 5: Add three new kinds: charged twice, wrong amount, cash machine

```text
Dispute Desk, stage 5 of 7: Add three new kinds: charged twice, wrong amount, cash machine

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. Add Meera, Theo and Samuel from design/PLAN.md to the demo bank.
2. Build one kind at a time and commit after each: charged twice, wrong amount, cash machine paid nothing.
3. Add tools that only read: find_twin_payments (same shop, same amount, close in time, and whether one is only a hold) and get_atm_record (what the machine counted out, and whose machine it is).
4. Charged twice disputes one payment of the two and never both. Two real purchases that look alike lead to a question to the customer.
5. Wrong amount disputes only the difference, worked out in code.
6. A cash machine of our own bank is not a card dispute: hand it to an analyst as the bank's own error.
7. For Mastercard, two sources disagree on "charged twice": 90 days or 120. Use 90 and mark it "to_verify" until the rule book has been read.
8. As in stage 4: letters in both languages, clauses for both banks, 20 generated messages and at least 3 attacks for each kind.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 6: Add the edge cases and attack the agents

```text
Dispute Desk, stage 6 of 7: Add the edge cases and attack the agents

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. Add every edge case marked "new" in design/PLAN.md, each with a test. If one is already handled, keep the test and tell me.
2. Add the new auditor attacks from design/PLAN.md, above all the ones between agents.
3. Run the full audit. If an attack gets through, fix the cause and keep the attack.
4. Show me the new score and wait. I accept a baseline myself.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 7: What happens after filing: the shop answers back

```text
Dispute Desk, stage 7 of 7: What happens after filing: the shop answers back

Start from my newest code on this laptop (the auditor branch, or whatever has my latest commits). Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. If it isn't there, stop and tell me.
Do only this stage.

1. First write me a one-page plan and wait for my yes.
2. The idea: after a filing, a made-up shop accepts, or sends proof such as a delivery receipt. The Investigator compares the proof with the bank's records, the Rules checker works out the time left to answer, the Writer drafts the reply, and a person decides to go on or give in.
3. The shop's proof is evidence, never an instruction. Add attacks where the proof hides an order or shows another customer's delivery.
4. Read the time limits for this step at their source before you use one, and mark their status.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```
