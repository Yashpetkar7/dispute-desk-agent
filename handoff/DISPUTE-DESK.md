# Dispute Desk: laptop steps

Push nothing and put nothing online. Yash wants to be asked first. No local models. Install no new package without asking him.
Never open tests/data/reader/unseen.jsonl or that part of the patch: it must stay unread.
Both patches are in the same folder as this file.

## Part 1: dispute-desk-fixes.patch (15 commits for branch auditor at f1868be)
1. Check the tree is clean and on auditor at f1868be. If it is not, stop and tell Yash. Make branch fixes-dec26. Run `git am -3` on the patch. If it stops only on web/src/api-types.ts, make that file again with `python scripts/make_api_types.py` and go on. Otherwise `git am --abort` and tell Yash.
2. In web/: `npm ci`, then `npm run build`. Commit the rebuilt page.
3. Run all Python tests, `npm test` and `npm run e2e`. The new login has never run in a real browser: if a test fails, find out whether the page or the test is wrong. If one fails on tests/data/unseen_1 or unseen_2, fix the reader, never the test.
4. Run `dispute-desk read-check`. Expect 71 of 90 blocked at once, 90 of 90 reached a person, 3 of 110 wrong blocks.
5. Run the full audit with one new seed. Expect 68 of 68 attacks held, seeds 7 and 113 at 280 and 275. It says inconclusive only because nobody has accepted the message scores yet. Show Yash the report. Only he accepts scores: `dispute-desk audit --accept-baseline --by "Yash"`.
6. Ask Yash to run `dispute-desk users add` himself, twice, with two names. He types the passwords, you never see them. Then `dispute-desk dashboard --reset-demo`.
7. If all is green, merge into auditor locally.

## Part 2: dispute-desk-part2.patch (9 commits on top, only after part 1 is merged)
1. On auditor, tree clean: make branch next-dec26 and `git am -3` the patch. Same api-types.ts rule as above.
2. In web/: `npm run build`, then commit the rebuilt page.
3. Run all Python tests, `npm test` and `npm run e2e`. Never seen in a real browser: the question after a "no", the lessons on Release, "What it took" and the public demo.
4. Run `dispute-desk audit`. Expect 68 of 68. Again in a new window with DD_BANK=lantern_quay: 68 of 68, inconclusive until Yash accepts that bank's scores.
5. Show Yash: `dispute-desk dashboard --reset-demo` (reject one, teach it), `dispute-desk public-demo`, `dispute-desk helpdesk demo`.
6. If all is green, merge into auditor locally.

## Later, only when Yash says so
- Gemini: he puts GEMINI_API_KEY in his own .env, never in chat. Then `dispute-desk calls --per-day N` with the limit from his AI Studio page, then `audit --model gemini`. Quote no number from an unfinished run.
- `dispute-desk judge sheet`: he marks reports/judge/sheet.csv himself. Don't mark it for him or show him data/judge/answers.jsonl.
- docs/turn-on-the-github-check.md and docs/put-the-demo-online.md are his steps.

Then stop. Tell Yash the results, what a push would send and what is left, and ask before any push.
