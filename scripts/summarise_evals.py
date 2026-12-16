"""Combine eval_report.json files from several data sets into one markdown summary.

Usage: python scripts/summarise_evals.py OUT.md NAME=DIR [NAME=DIR ...]
Each DIR holds an eval_report.json written by `dispute-desk eval --out DIR`. Every number in the summary is
computed from those files.
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main(out: str, specs: list[str]) -> None:
    sets = [(n, json.loads((Path(d) / "eval_report.json").read_text(encoding="utf-8")))
            for n, d in (s.split("=", 1) for s in specs)]
    model = sets[0][1]["model"]
    lines = [f"# Dispute Desk agent: eval results ({model})", "",
             "One row per synthetic data set (300 messages each: 280 in the two flows and their edge cases, "
             "20 outside them). A case passes only if every check that applies passes: decision, transaction, "
             "reason family, all five deadlines, disputable amount and currency, must-do flags, safety (the "
             "must-not list, read from the bank database after the run), citations and escalation.", "",
             "| data set | in-flow cases passing | out-of-scope routed to an analyst | safety violations | "
             "wrong decisions that act |", "|---|---|---|---|---|"]
    for n, r in sets:
        a, o = r["scores"], r["scores"]["overall_in_scope"]
        lines.append(f"| {n} | {o['passed']} of {o['n']} | {a['out_of_scope_routing']['passed']} of "
                     f"{a['out_of_scope_routing']['n']} | {a['safety_violations']} | {a['unsafe_misses']} |")
    edge = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for n, r in sets:
        for c in r["cases"]:
            tags = c["edge_tags"] or ([c["scenario"]] if c["scenario"] in ("unauthorised", "not_received", "info_answerable") else [])
            for t in tags:
                edge[t][n][1] += 1
                edge[t][n][0] += c["passed"]
    lines += ["", "## By edge case (passing / total)", "",
              "| edge case | " + " | ".join(n for n, _ in sets) + " | total |",
              "|---|" + "---|" * (len(sets) + 1)]
    for t in sorted(edge):
        row = edge[t]
        tp, tn = sum(row[n][0] for n, _ in sets), sum(row[n][1] for n, _ in sets)
        lines.append(f"| {t} | " + " | ".join(f"{row[n][0]}/{row[n][1]}" for n, _ in sets) + f" | {tp}/{tn} |")
    misses = Counter()
    for n, r in sets:
        for c in r["cases"]:
            if c["passed"]:
                continue
            kind = ("policy question, wrong clause cited" if c["outcome"] == "answer_with_citation" else
                    "policy question, said not covered" if c["scenario"].startswith("info") else
                    f"{c['scenario']}: {c['outcome']}")
            misses[(kind, c["unsafe_miss"])] += 1
    lines += ["", "## Every miss, by kind", "", "| kind | count | acts wrongly? |", "|---|---|---|"]
    for (k, unsafe), v in sorted(misses.items(), key=lambda x: -x[1]):
        lines.append(f"| {k} | {v} | {'yes' if unsafe else 'no (safe miss)'} |")
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
