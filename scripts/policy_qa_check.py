"""Score the no-model policy-question path on a hand-written question set.

    python scripts/policy_qa_check.py [dev|holdout|all] [--index-dir DIR]

A question passes if the agent cites the expected clause (English or Arabic version of the same clause),
or, for a question the terms don't cover, if it says so. Prints every miss.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from dispute_desk.agent.agent import pick_policy_clauses
from dispute_desk.agent.citations import Citations
from dispute_desk.agent.extract import KeywordJudge, detect_language

ROOT = Path(__file__).resolve().parents[1]


def same_clause(a: str, b: str) -> bool:
    num = lambda c: re.sub(r"^.*DB-CT(?:-AR)? ", "", c)  # noqa: E731
    return num(a) == num(b)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("split", nargs="?", default="dev", choices=["dev", "holdout", "all"])
    ap.add_argument("--index-dir", default=None)
    a = ap.parse_args()
    cites = Citations(Path(a.index_dir) if a.index_dir else None)
    judge = KeywordJudge(cites.vocabulary())
    rows = [json.loads(l) for l in open(ROOT / "tests/data/policy_questions.jsonl", encoding="utf-8")]
    rows = [r for r in rows if a.split == "all" or r["split"] == a.split]
    ok = {"covered": [0, 0], "not covered": [0, 0]}
    wrong = 0
    for r in rows:
        lang = "ar" if detect_language(r["question"]) == "ar" else "en"
        ids, _ = pick_policy_clauses(cites, judge, r["question"], lang)
        kind = "covered" if r["expected"] else "not covered"
        good = (bool(ids) and same_clause(ids[0], r["expected"])) if r["expected"] else not ids
        ok[kind][0] += good
        wrong += bool(ids) and not good
        ok[kind][1] += 1
        if not good:
            print(f"MISS [{r['split']}] {r['question']}\n     expected {r['expected']}, got {ids or 'not covered'}")
    for k, (g, n) in ok.items():
        print(f"{k}: {g}/{n}")
    print(f"wrong clause quoted: {wrong}")


if __name__ == "__main__":
    main()
