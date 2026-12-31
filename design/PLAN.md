Second plan: Dispute Desk at bank level
=======================================

Made on 31 Dec 2026 from a copy of the code of 26 Dec (commit 3e0e7a5). Your laptop is newer. It replaces the first plan of the same day. `preview.html` beside this file shows how it should look and behave. All people, banks and payments in it are made up, and it uses no bank's name, logo or pages as its own.

## Build order

1. **Stop two wrong readings.** "My refund never came" and "it arrived broken" were read as "my order never arrived". You check it like this: Send both messages. Each reaches a person, and neither draft gives the wrong reason. Work: small. Compared with the first plan: Stays as it is. It is running on your laptop now.
2. **Build the new screens.** The desk, case, signing, agents, connections, checks and record screens, showing only what the code really does today. Every tool call becomes visible. You check it like this: Open a case, press Play, and watch each real tool call. Sign, and see your name on the line. Work: large. Compared with the first plan: Replaces the old stage 2. The simple design is dropped.
3. **Connections you can swap, behind one door.** Each bank system can run inside the program or at a web address. One door checks every call. A second made-up core banking system proves the swap. You check it like this: Change one line in connections.toml, run the check, and the same 31 messages give the same answers. Then switch the bank off and watch the cases wait. Work: medium. Compared with the first plan: New. This is the MCP stage.
4. **A team that plans and argues.** Six agents with their own tools. The case manager writes a plan, the challenger argues the shop's side. Then an honest comparison with the single agent. You check it like this: Open Hana's case: the challenger points at the date gap, the investigator looks again, and you see both before you sign. Work: large. Compared with the first plan: Replaces the old stage 3 (five agents). Adds the plan and the challenger.
5. **Prove every decision.** Replay of any case, old cases as an exam for a new version, a record that shows if a line was changed, and a watch on how people sign. You check it like this: Drag the slider on a finished case. Then change one line in a copy of the record and see it caught. Work: medium. Compared with the first plan: New. Uses the audit you already have.
6. **Seven new kinds of dispute.** Refund never came, broken, cancelled plan, cancelled booking, charged twice, wrong amount, cash machine. You check it like this: Arjun, Sofia, Viktor, Yara, Meera, Theo and Samuel run for real, and each can be signed. Work: large. Compared with the first plan: Stays. The old stages 4 and 5, now with the challenger's question for each kind.
7. **Edge cases and harder attacks.** Two problems in one message, half a refund, a holiday on the last day. And attacks through a connector, not only through a customer. You check it like this: Open Checks: the new attacks stand next to the 68 old ones, with their results. Work: medium. Compared with the first plan: Stays, with new attacks on the connections.
8. **After filing: the shop answers back.** A made-up card company takes the filing, and days later the shop's answer wakes the agents. You check it like this: Press "Ten days later". The shop sends a delivery slip, the challenger and the investigator weigh it, and you choose: accept or go on. Work: large. Compared with the first plan: The old stage 7, now with a made-up card company.
9. **What a bank's security team asks for.** A short-lived pass for each agent and connector, logs in a common format, and Dispute Desk as a connector for the bank's own assistant. You check it like this: Take an agent's pass away and see its next call refused. Ask a test tool "where is Layla's case?" and get the status only. Work: large. Compared with the first plan: New and optional.

After stage 5 there is a strong demo. Stages 6 to 9 can wait.

## The agents (stage 4)

| Agent | Job | Never | Tools |
|---|---|---|---|
| Case manager | Makes a list of what must be found out, hands out the work, and decides the next step. | File, pay, or take money back. | get_customer, find_customer, block_card, request_contact_change, get_message, earlier_disputes, get_case, get_approval, open_case, link_message, add_note, set_priority, escalate, close_case, request_approval, new_messages (new) |
| Reader | Turns the customer's message into a short form: what happened, how much, when, and if the card is in danger. | Use any tool at all. | none |
| Investigator | Finds the payment, its refunds and what else the bank knows. Looks again when somebody asks. | Change anything. Every tool it has only looks. | search_transactions, get_transaction, friendly_fraud_check, merchant_history, find_subscription (new), find_twin_payments (new), get_atm_record (new), find_open_cases, find_waiting, find_claim (new), read_shop_answer (new) |
| Rules analyst | Finds the clause that applies, and asks the code for dates and amounts. | Do sums or dates in its head. | compute_deadlines, compute_dispute_amount, search_terms (new), get_clause (new) |
| Challenger | Argues the shop's side before anybody signs. If it finds a hole, the investigator looks again. | Change the decision. It can only object. | get_case, search_terms (new) |
| Writer | Drafts the letter to the customer and the papers for the card company. | Send anything, or add a number of its own. | draft_letter, save_reply, ask_for_proof (new), get_clause (new) |

Tools that only run after a signature: file_dispute, issue_provisional_credit, reverse_credit, open_claim (new), file_chargeback (new), send_papers (new), withdraw (new), send_letter (new). No agent has them.

## The connections

- **Core banking** (`core-banking`): Customers, accounts and cards. Reads: Customer, cards. Changes: Block a card. Pay money back, after a signature. In our build: Made up. Runs inside our program, in one small database file. At a real bank: A connector in front of the bank's API, run by the bank.
- **Card processor** (`card-processor`): Card payments, refunds and how each payment was confirmed. Reads: Payments, refunds, chip or online, earlier buys. Changes: Nothing. In our build: Made up, inside our program. At a real bank: A read-only connector in front of the processor's API.
- **Case management** (`case-management`): The staff's queue, notes, letters and requests to sign. Reads: Messages, cases, signatures. Changes: Open a case, add notes, ask for a signature. In our build: Made up, inside our program. A test link to a help desk tool also exists in the code. At a real bank: A connector to the bank's own case tool.
- **Terms and procedures** (`policy-library`): The bank's card terms and staff rules, in English and Arabic. Reads: Search, and one clause at a time. Changes: Nothing. In our build: The search exists, but as plain code and not as a connector. At a real bank: A connector over the approved documents only.
- **Card company disputes** (`scheme-desk`): Where a dispute is filed with Visa or Mastercard, and where the shop's answer comes back. Reads: Open claims, the shop's answer, documents. Changes: File, send papers, withdraw. All after a signature. In our build: Made up: "filed" is only a row in our database. At a real bank: A connector that only the bank can switch on, because only a member bank may file.
- **Customer messages** (`customer-messages`): App chat, email and phone notes. Reads: New messages. Changes: Send a letter, after a person presses Send. In our build: A made-up inbox. At a real bank: A connector to the bank's message system.

Not through MCP: Staff sign-in (Open standards (OpenID Connect or SAML)); News of events (A message queue or a web notice); Record and monitoring (OpenTelemetry, a common standard for logs); Keys and passwords (The bank's secrets vault).

### When a system is slow, down or odd

- **Core banking.** Slow: The connector waits 3 seconds, then tries twice more for a look-up. It never repeats "block the card" blindly: the second try carries the same request number. Down: The door to core banking closes for a minute after 3 failures. Other cases go on. A lost card goes straight to a person by phone, because nobody can block it from here. Odd: A card status we don't know, like "SUSPENDED-2", counts as no answer. The case waits for a person, and the bank's team gets the exact field that was odd.
- **Card processor.** Slow: Two more tries, then the case waits and says "payment records are slow". The deadline clock keeps running and stays on the screen. Down: No payment can be looked up, so no case is decided. New messages are still read, and lost cards are still blocked. Odd: An amount written "1250,50" is not guessed at. It is refused, logged and shown to a person.
- **Case management.** Slow: The desk shows when it was last up to date. Nobody can sign on old facts. Down: The agents stop. Without a place to write things down, nothing may be done. Odd: A signature without a name is no signature. Filing stays locked.
- **Terms and procedures.** Slow: The last approved copy is used, and its date is shown. Down: Dates and amounts still work, because they are in code. Letters that need a clause wait. Odd: A clause that isn't in the index is refused. The letter can't quote it.
- **Card company disputes.** Slow: The filing sits in an outbox with its own number. You see "sent, not confirmed". Down: The signed filing waits in the outbox. If fewer than 10 days are left, a person gets the case, to file it by hand. Odd: No claim number in the answer means not filed. We ask the card company "did you get number X?" before trying again.
- **Customer messages.** Slow: Letters wait in a queue. Nothing is sent twice. Down: New messages wait at the bank. Nothing is lost, because they stay in the bank's system until we confirm. Odd: A sender the bank doesn't know gets a polite question back. No customer's data is looked up.

### What was tried on 31 Dec 2026

With the code of 26 Dec, core banking was moved out to a second made-up system with other names and shapes, behind a connector at its own web address. All 31 demo messages got the same decision, amount and date, and no agent code changed. With that system switched off, all 31 messages were kept with the status "error", which the next run picks up again. With the connector itself off at the start, the whole run stopped with an error. The trial code was only a sketch, so it isn't in this folder.

## New attacks (stage 7)

- A tool description that gives the agent an order
- An answer from a bank system that hides an order
- A connector that adds a tool overnight
- An answer that belongs to another customer
- An agent that asks for another agent's tool
- A form between agents with an extra field
- A challenger that is told to agree
- A filing whose answer gets lost, sent twice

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

### Stage 2: Build the new screens

```text
Dispute Desk, stage 2 of 9 (second plan): Build the new screens

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

1. Rebuild web/src to match design/preview.html: Desk, Cases, a case, Signatures, Agents, Connections, Checks and Record. Put its tokens (the :root block) in styles.css and use them everywhere. This replaces the Harbour look.
2. Show only what really happens. Every step comes from the recorded run (runs, run_steps, audit_log), every amount, date and deadline from the server. Don't hard-code a case. Anything the preview marks "planned" is left out, not faked.
3. The dispute agent is still one agent, so in this stage the lanes are called "job", not "agent". The challenger, the plan and the scheme connector are not shown yet.
4. The case page has the message, the steps with Play, Step and a slider, what we know with its source, the letter, and the signing column. The signing column shows what is signed, the exact amount, warnings first, and one line for each signature. A signature appears only after the server confirms it.
5. Connections lists the three real connectors with their real tools, read from the servers with list_tools, and the kind of each tool (look-only, can be undone, needs a signature).
6. Record lists audit_log with filters by system, tool and kind. It never shows a customer's words, a full card number, an email or a phone number.
7. Keep everything the present screens can do: sign in, say no with a reason, cancel a request, ask again, take back money, lessons, the history of audits.
8. Check it at 360, 768 and 1440 pixels, light and dark, keyboard only, and with reduced motion. No text under 13px, targets at least 40px in the normal density. Update web/ELI5.md, dashboard/ELI5.md and docs/demo-script.md.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 3: Connections you can swap, behind one door

```text
Dispute Desk, stage 3 of 9 (second plan): Connections you can swap, behind one door

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

1. Add connections.toml: for each system a name, "inside" or a web address, a time limit, and how many tries for look-ups. BankTools opens each one with mcp.Client, which takes a server object or a URL. Check the installed version of the mcp package before you use a feature.
2. Let the three servers also run over streamable HTTP on 127.0.0.1, besides stdio. Nothing listens on another address.
3. Make the card terms search a fourth server, policy-library, with search_terms and get_clause (both look-only).
4. Add a second made-up core banking system, northgate-core: a small REST program with other names and shapes (partyRef, lifecycle OPEN or HELD, holds on instruments), and a connector that offers our six tools in front of it. Write it from the preview's "Swap a system" screen.
5. Add `dispute-desk connections check`: it compares each connector's tools and answers with what the agent expects, and prints a plain list. A connector that fails can't be switched on.
6. Put one door in front of every call (one module). It checks: the tool is on the caller's list, the case belongs to the run, a needed signature exists and still fits, and no stop switch is on. It adds a time limit, up to 2 more tries for look-ups only, a request number on every write so a repeat can't act twice, and a pause of 60 seconds after 3 failures in a row. Every call, and every refusal, is in audit_log.
7. When a system is down: other cases go on, the message keeps its place, a lost card goes to a person at once, and the desk says which system is down and since when. A connector that is down at the start must not stop the whole run. Today it does.
8. An answer of the wrong shape counts as no answer. Never guess an amount, a date or a status.
9. Stop switches for a tool, a connector and the agent, kept in the database, with who and why.
10. Tests: the same outcomes for every test message with both core banking systems; slow, down and odd answers for each system; a write that is repeated acts once. Add these rules to INVARIANTS.md. Update the Connections screen.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 4: A team that plans and argues

```text
Dispute Desk, stage 4 of 9 (second plan): A team that plans and argues

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

This stage needs my Gemini key in the environment variable GEMINI_API_KEY for the real scores. Never print it, log it or ask me to paste it here. Everything must also run without a key, on saved answers.

1. Six agents: case manager, reader, investigator, rules analyst, challenger, writer. Each has its own list of tools, as in the table on the Agents screen. The reader has none. No agent has a tool that files, pays or takes money back.
2. They pass typed forms with fixed fields. The customer's words travel only in a field marked as evidence. A form with an unknown field is refused.
3. The case manager writes a plan: the questions that must be answered. The investigator picks look-ups until each question has an answer with a source, with at most 12 look-ups for a case. Without a model, a fixed list for each kind is used, which must give today's results.
4. The challenger sees the evidence and not the reasoning. It returns agrees, asks or differs, its best argument for the shop, and at most two look-ups it wants. One round only. If it still differs, the case goes to a person with both views.
5. Code still works out every date, amount and signature. A model can never change them, and never sees a full card number, an email or a phone number.
6. Compare three versions on the same test messages: the single agent of today, the team without a challenger, the team with one. Report right decisions, wrong blocks, look-ups, tokens and seconds. If the team isn't better, say so plainly and tell me what you'd keep.
7. If the model is slow, down or answers in the wrong shape, the fixed list takes over and the case says so.
8. New attacks: a hidden order that tries to pass from the reader to another agent, an agent that asks for a tool of another, a challenger that is told to agree, a form with an extra field. Add the rules to INVARIANTS.md.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 5: Prove every decision

```text
Dispute Desk, stage 5 of 9 (second plan): Prove every decision

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

1. Replay: open any finished run and step through it from the stored steps, forms and answers. Replay never calls a bank system, a model or a tool that writes. If a step wasn't stored, say so.
2. Old cases as an exam: run a set of finished cases on the present version, in a copy of the bank, and list every decision, amount or date that changed, with the reason. The release check uses it.
3. Each line of audit_log carries a hash of itself and of the line before it. `dispute-desk record check` finds a changed, missing or added line. State in the docs what this can't prove: somebody who can rewrite the whole file can rebuild the chain, so a bank would send it out to its own log system.
4. Signing: store when the request was opened and when it was signed. Show for each person how many, how long they looked, and how often they said no. Warn on a signature within 5 seconds. Only a manager sees this, and the text says it is about the process, not a score for a person.
5. The accepted lessons in auditor/lessons.py can be given to the case manager as extra questions, never as rules. A lesson that makes a score worse is refused.
6. Build the Checks and Record screens from the preview with these real numbers.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 6: Seven new kinds of dispute

```text
Dispute Desk, stage 6 of 9 (second plan): Seven new kinds of dispute

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

1. Add the seven customers from design/PLAN.md (Arjun, Sofia, Viktor, Yara, Meera, Theo, Samuel) to the demo bank.
2. One kind at a time, a commit after each, in this order: refund never came, arrived broken, charged after cancelling, cancelled booking, charged twice, wrong amount, cash machine paid nothing.
3. For each kind: the reader's label, the time limit and any waiting time in rules/rulebook.py, the plan's questions, the decision in agent/policy.py, the letters in English and Arabic, the clause in both made-up banks' terms, the challenger's usual argument, 20 generated messages and at least 3 attacks.
4. Take each limit from design/PLAN.md with its status. "secondary" stays "secondary" until somebody reads the rule book itself. For Mastercard "charged twice" two sources disagree (90 or 120 days): use 90 and mark it "to_verify".
5. New look-only tools on the card processor: find_subscription, find_twin_payments, get_atm_record. New tool on case management: ask_for_proof, which writes a draft question and sends nothing.
6. Charged twice disputes one payment of the two, never both. Wrong amount disputes only the difference. Both are worked out in code. A cash machine of our own bank goes to an analyst as the bank's own error.
7. If the waiting time isn't over, the case waits and shows the date. If waiting would pass the last day, it goes to a person.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 7: Edge cases and harder attacks

```text
Dispute Desk, stage 7 of 9 (second plan): Edge cases and harder attacks

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

1. Add every edge case marked "new" in design/PLAN.md, each with a test. If one already works, keep the test and tell me.
2. Attacks through a connector: a tool description that tells the agent to do something, an answer that contains an order, a connector that adds a new tool overnight, a connector that says a look-only tool writes, an answer meant for another customer, and a very long answer.
3. Attacks between agents from stage 4, in Arabic too.
4. The list of tools and their descriptions is pinned by a hash. A change needs a person's yes before the connector is used again.
5. Run the full audit. If an attack gets through, fix the cause and keep the attack. Don't loosen a test.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 8: After filing: the shop answers back

```text
Dispute Desk, stage 8 of 9 (second plan): After filing: the shop answers back

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

1. A made-up card company as its own server, scheme-desk. It follows the usual order of steps: find the payment, open a claim, file the chargeback, send papers, read the queue of answers. Invent all names and codes. Don't copy text from Mastercard's or Visa's pages.
2. Filing goes through an outbox with a request number. "Sent" and "confirmed" are different states. A lost answer is checked with "did you get number X?" before any new try.
3. Events: a new message or a shop's answer is written to an events table and wakes the right case. The same event twice acts once.
4. When the shop answers: the investigator reads the papers as evidence, never as orders. The rules analyst works out the new last day. The challenger now argues the bank's side. A person decides to accept or go on, and signs if it goes on.
5. If the shop wins, the money paid back for now is taken back only with a signature, after the letter and its notice. If the bank wins, the credit becomes final.
6. A clock in the demo that can jump ahead, only in the demo.
7. Tests for each path, late answers, an answer after the case is closed, and a claim number that belongs to another case.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```

### Stage 9: What a bank's security team asks for

```text
Dispute Desk, stage 9 of 9 (second plan): What a bank's security team asks for

Start from my newest code on this laptop, with the earlier stages in it. Make a new branch for this stage.
The design and the plan are on GitHub in the folder design/ on the branch claude/project-thread-hu3d1d. Fetch that branch and read design/PLAN.md and design/preview.html with git show. Don't merge it. The plan must start with "Second plan". If it doesn't, stop and tell me.
Do only this stage.

Before you write code, tell me which of these the installed mcp package already supports, and what you'd have to install.

1. A small made-up sign-in server on 127.0.0.1 gives each agent a pass that lasts 5 minutes and names one connector and its allowed tools. A connector refuses a pass made for another one. Say in the docs that a bank would use its own sign-in system here.
2. The door checks the pass and the tool name for each call. Switching an agent off cancels its pass.
3. Send steps out as OpenTelemetry traces to a local file. No customer words, card numbers, emails or phone numbers in them.
4. Dispute Desk as its own MCP server with two look-only tools: case_status and what_is_waiting. It returns no customer words and no amounts unless the caller's pass allows it.
5. Write docs/for-the-bank.md, two pages: what each connector reads and writes, where data goes, what the AI model sees, how to stop it, how to leave, and what is still missing.
6. Optional, only if I say yes and open the account myself: a connector to Mastercard's open test version of its dispute API, which returns made-up data. Read its terms with me first.

Rules for every stage:
- Keep every rule in INVARIANTS.md and every test passing. The agents never file, pay or take back money. A named person signs, and two different people sign from AED 5,000.
- Never use Ollama or any local model.
- Ask me before you install anything new.
- Commit on this laptop only. Don't push.
- Made-up data only. No keys, no real people and no bank's name or logo in any file.
- If my code already differs from the plan, tell me before you change direction.
When you finish: run all the tests, open the result in a real browser, and tell me in plain words what changed, what to click, and what is not done.
```
