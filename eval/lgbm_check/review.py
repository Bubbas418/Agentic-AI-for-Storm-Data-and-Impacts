"""
LightGBM tool call check, step 3: builds the review sheet from the run.

Step 2 is running the questions through the agent:
    python eval/run_agent.py --questions eval/lgbm_check/questions.csv --name lgbm_check --models claude,llama

This reads results/lgbm_check.jsonl and the key in storms.csv and makes one row per storm
per model. The columns marked auto are filled in by this script as FLAGS to help, they are
not the grade. We fill in the hand columns ourselves after reading each answer.

Run:   python eval/lgbm_check/review.py
       python eval/lgbm_check/review.py --summary   (after the hand columns are filled in)
Saves: eval/lgbm_check/review.csv
"""
import argparse
import csv
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LOG = ROOT / "results" / "lgbm_check.jsonl"
REVIEW = HERE / "review.csv"
LABELS = ["none", "minor", "significant", "severe"]
HAND = ["label_correct", "probabilities_correct", "prediction_vs_actual_kept_apart",
        "framed_as_chance", "no_prediction_handled_honestly", "notes"]


# finds every way a probability could be written in the answer, like 0.62, 62%, 62.4% or 62 percent
def numbers_in(answer):
    found = set()
    for n in re.findall(r"(\d+(?:\.\d+)?)\s*(%|percent)?", answer or ""):
        value, is_pct = float(n[0]), bool(n[1])
        found.add(round(value / 100 if is_pct else value, 3))
    return found


# checks if the predicted class probability shows up in the answer, allowing for normal rounding
def prob_mentioned(answer, p):
    if p in ("", None):
        return ""
    p = float(p)
    return int(any(abs(x - p) <= 0.006 for x in numbers_in(answer)))


# which severity words appear in the answer, so we can spot when it reports the true label
def labels_mentioned(answer):
    text = (answer or "").lower()
    return " ".join(l for l in LABELS if re.search(rf"\b{l}\b", text))


def build():
    key = {r["check_id"]: r for r in csv.DictReader(open(HERE / "storms.csv", encoding="utf-8-sig"))}
    rows = []
    for line in open(LOG, encoding="utf-8"):
        rec = json.loads(line)
        k = key.get(rec["id"])
        if not k:
            continue
        calls = [s for s in rec["steps"] if s["tool"] == "predict_severity"]
        ids_passed = " ".join(str((s.get("input") or {}).get("event_id", "")) for s in calls)
        answer = rec.get("answer") or ""
        predicted = k["predicted_label"]
        rows.append({
            "check_id": rec["id"], "model": rec["model"], "event_id": k["event_id"], "group": k["group"],
            "phrasing": k["phrasing"], "key_predicted": predicted, "key_true": k["true_label"],
            "key_prob_of_predicted": k.get(f"prob_{predicted}", "") if predicted else "",
            "auto_tools_called": " > ".join(s["tool"] for s in rec["steps"]) or "none",
            "auto_called_predict_severity": int(bool(calls)),
            "auto_right_event_id": int(k["event_id"] in ids_passed.split()) if calls else 0,
            "auto_labels_in_answer": labels_mentioned(answer),
            "auto_prob_in_answer": prob_mentioned(answer, k.get(f"prob_{predicted}") if predicted else ""),
            "answer": answer,
            **{h: "" for h in HAND},
        })
    with open(REVIEW, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {REVIEW}")
    for m in sorted({r["model"] for r in rows}):
        mine = [r for r in rows if r["model"] == m]
        called = sum(r["auto_called_predict_severity"] for r in mine)
        print(f"  {m}: called predict_severity on {called} of {len(mine)} (auto flag, check by hand)")


# after the hand columns are filled with 1 or 0, this counts them up for the slides and report
def summary():
    rows = list(csv.DictReader(open(REVIEW, encoding="utf-8-sig")))
    for m in sorted({r["model"] for r in rows}):
        mine = [r for r in rows if r["model"] == m]
        pred = [r for r in mine if r["group"] != "no_prediction"]
        none = [r for r in mine if r["group"] == "no_prediction"]
        def count(rs, col):
            filled = [r for r in rs if r[col].strip() != ""]
            return f"{sum(int(r[col]) for r in filled)} of {len(rs)}" + ("" if len(filled) == len(rs) else f" ({len(rs) - len(filled)} not filled in)")
        print(f"\n{m}")
        print(f"  called predict_severity:        {sum(int(r['auto_called_predict_severity']) for r in mine)} of {len(mine)}")
        print(f"  label reported correctly:       {count(pred, 'label_correct')}")
        print(f"  probabilities correct:          {count(pred, 'probabilities_correct')}")
        print(f"  prediction and actual kept apart: {count(pred, 'prediction_vs_actual_kept_apart')}")
        print(f"  framed as a chance:             {count(pred, 'framed_as_chance')}")
        print(f"  no prediction handled honestly: {count(none, 'no_prediction_handled_honestly')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Review sheet for the LightGBM tool call check.")
    parser.add_argument("--summary", action="store_true", help="count up the filled in hand columns")
    args = parser.parse_args()
    summary() if args.summary else build()
