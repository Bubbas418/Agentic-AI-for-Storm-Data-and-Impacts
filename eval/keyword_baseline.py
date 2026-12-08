"""
Keyword rules baseline for RQ2 (from the proposal): instead of the agent deciding which
tool a question needs, simple keyword rules pick it. If the agent beats this, it means it
actually understands what a question needs instead of just matching words.

The rules were written from our question templates BEFORE the test set was run, and they
should not be changed after looking at the test results, otherwise the baseline is tuned
to the answers and the comparison means nothing.

The rules are checked top to bottom and the first one that matches wins. Anything that
matches nothing goes to run_sql, since most questions are plain database questions.
This baseline can never refuse, it always picks a tool, which is part of why it is a baseline.

Run:   python eval/keyword_baseline.py --questions eval/questions/test.csv
Saves: results/keyword_baseline_<question file name>.csv, and prints tool accuracy
"""
import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))
from run_agent import expected_tools          # same expected tool parsing the agent runs use

# (tool, the words that send a question to it). order matters, the first match wins
RULES = [
    ("get_active_alerts", [r"\bright now\b", r"\bcurrently\b", r"\bactive (alert|warning)s?\b", r"\btoday\b"]),
    ("predict_severity", [r"\bpredict", r"\bmodel (say|think|expect)", r"\bexpected (its )?(impact|severity)\b",
                          r"\bhow bad would\b", r"\bseverity level\b"]),
    ("find_outliers", [r"\bunusual\b", r"\boutliers?\b", r"\banomal", r"\bstand(s)? out\b", r"\batypical\b",
                       r"\bisolation forest\b"]),
    ("find_patterns", [r"\btogether\b", r"\bsame episode\b", r"\bcome with\b", r"\bco-?occur", r"\brules?\b",
                       r"\blift\b", r"\bconfidence\b", r"\bcombinations?\b", r"\bpatterns?\b", r"\bpairs?\b"]),
    ("search_narratives", [r"\bnarratives?\b", r"\bdescri(be|bed|ption)\b", r"\breports? (say|mention)",
                           r"\bmention", r"\bwritten\b", r"\baccording to the report\b"]),
]


def pick_tool(question):
    q = (question or "").lower()
    for tool, patterns in RULES:
        if any(re.search(p, q) for p in patterns):
            return tool
    return "run_sql"


def main():
    parser = argparse.ArgumentParser(description="Keyword rules baseline for tool choice (RQ2).")
    parser.add_argument("--questions", default=str(ROOT / "eval" / "questions" / "practice.csv"))
    args = parser.parse_args()

    with open(args.questions, encoding="utf-8-sig", newline="") as f:
        questions = [r for r in csv.DictReader(f) if r.get("id", "").strip()]

    out_path = ROOT / "results" / f"keyword_baseline_{Path(args.questions).stem}.csv"
    out_path.parent.mkdir(exist_ok=True)
    by_type = defaultdict(lambda: [0, 0])
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "type", "question", "expected_tool", "picked_tool", "tool_correct"])
        for q in questions:
            expected = expected_tools(q.get("expected_tool"))
            picked = pick_tool(q["question"])
            correct = int(picked in expected)
            by_type[q.get("type", "")][0] += correct
            by_type[q.get("type", "")][1] += 1
            w.writerow([q["id"], q.get("type", ""), q["question"], " or ".join(sorted(expected)), picked, correct])

    total = sum(c for c, _ in by_type.values())
    n = sum(t for _, t in by_type.values())
    print(f"Keyword rules tool accuracy: {total} of {n} ({100 * total / n:.1f}%)")
    for t, (c, k) in sorted(by_type.items()):
        print(f"  {t:<14} {c} of {k}")
    print(f"Saved {out_path}")


if __name__ == "__main__":
    main()
