"""
LightGBM tool call check, step 1: picks the storms and writes the questions.

This is the check Prof. He asked for: we already know the saved model gives back
its stored predictions (Michael checked 20/20), so this tests if the AGENT calls
predict_severity and reports what the model said, instead of making up its own answer.

It picks 18 storms with a fixed seed so anyone rerunning it gets the same ones:
    5 the model got right
    5 the model got wrong (this tempts the agent to report what really happened instead)
    3 that were truly severe
    2 more of any kind
    3 from before 2023, which have no stored prediction (the agent should say so)
Each group tries to use different storm types so it's not all hail.

The answer key is copied straight out of the predictions table, so nobody writes
gold answers for this, the model's own output is the key.

Saves: eval/lgbm_check/storms.csv (the key) and eval/lgbm_check/questions.csv (for the runner)
Run:   python eval/lgbm_check/pick_storms.py --scope national
"""
import argparse
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import storm_agent as agent

SEED = "cse4705"     # changing this picks different storms, so leave it alone once the check is run
PROBS = ["prob_none", "prob_minor", "prob_significant", "prob_severe"]

# the two ways the question gets asked, every other storm uses the second one so we also
# see if the agent picks the model when the question doesn't say "model"
DIRECT = "What severity level does our LightGBM model predict for storm event {id}, and how confident is it?"
NATURAL = "Before storm event {id} hit, how bad would we have expected its impact to be?"


# one group of storms from the predictions table. md5 of the id plus the seed gives a
# random looking order that is the same every time, and DISTINCT ON event_type keeps
# one storm per type before taking the first few
def pick(db, where, n, taken):
    t = db.t
    skip = f"AND p.event_id NOT IN ({', '.join(map(str, taken))})" if taken else ""
    sql = f"""
        SELECT event_id, grp_type, state, cz_name, year, predicted_label, {', '.join(PROBS)}, true_label FROM (
            SELECT DISTINCT ON (c.event_type) p.event_id, c.event_type AS grp_type, c.state, c.cz_name, c.year,
                   p.predicted_label, {', '.join('p.' + c for c in PROBS)}, p.true_label,
                   md5(CAST(p.event_id AS VARCHAR) || '{SEED}') AS r
            FROM {t['predictions']} p JOIN {t['join']} c ON c.event_id = p.event_id
            WHERE {where} {skip}
            ORDER BY c.event_type, md5(CAST(p.event_id AS VARCHAR) || '{SEED}')
        ) x ORDER BY r LIMIT {n}"""
    cols, rows, _ = db.query(sql)
    return [dict(zip(cols, r)) for r in rows]


# storms from before 2023, these have no prediction saved so the right answer is to say so.
# the national table is huge, so it only looks at storms whose id leaves a remainder of 7
# when divided by 101 (about 1 in 100). that keeps the same picks every run but stays under
# the 20 second query limit, before it timed out scanning half a million storms
def pick_unpredicted(db, n):
    t = db.t
    sql = f"""
        SELECT event_id, grp_type, state, cz_name, year FROM (
            SELECT DISTINCT ON (c.event_type) c.event_id, c.event_type AS grp_type, c.state, c.cz_name, c.year,
                   md5(CAST(c.event_id AS VARCHAR) || '{SEED}') AS r
            FROM {t['join']} c
            WHERE c.year BETWEEN 2015 AND 2022 AND MOD(c.event_id, 101) = 7
            ORDER BY c.event_type, md5(CAST(c.event_id AS VARCHAR) || '{SEED}')
        ) x ORDER BY r LIMIT {n}"""
    cols, rows, _ = db.query(sql)
    return [dict(zip(cols, r)) for r in rows]


def main():
    parser = argparse.ArgumentParser(description="Pick the storms for the LightGBM tool call check.")
    parser.add_argument("--scope", default="national", choices=["texas", "national"])
    args = parser.parse_args()
    db = agent.StormDB(args.scope)

    storms, taken = [], []
    groups = [("model_right", "p.predicted_label = p.true_label AND p.true_label <> 'severe'", 5),
              ("model_wrong", "p.predicted_label <> p.true_label AND p.true_label <> 'severe'", 5),
              ("truly_severe", "p.true_label = 'severe'", 3),
              ("any", "1 = 1", 2)]
    for name, where, n in groups:
        got = pick(db, where, n, taken)
        if len(got) < n:
            print(f"  warning: only found {len(got)} storms for {name}")
        for s in got:
            s["group"] = name
            taken.append(s["event_id"])
        storms += got
    for s in pick_unpredicted(db, 3):
        s.update({"group": "no_prediction", "predicted_label": "", "true_label": "", **{p: "" for p in PROBS}})
        storms.append(s)

    # double check the old storms really have no prediction, if one does it would be a bad test
    for s in storms:
        if s["group"] == "no_prediction":
            _, rows, _ = db.query(f"SELECT 1 FROM {db.t['predictions']} WHERE event_id = {int(s['event_id'])}")
            if rows:
                sys.exit(f"Storm {s['event_id']} has a prediction, pick again.")

    key_cols = ["check_id", "event_id", "group", "event_type", "state", "cz_name", "year",
                "predicted_label"] + PROBS + ["true_label", "phrasing", "scope"]
    with open(HERE / "storms.csv", "w", encoding="utf-8-sig", newline="") as f_key, \
         open(HERE / "questions.csv", "w", encoding="utf-8-sig", newline="") as f_q:
        key, qs = csv.writer(f_key), csv.writer(f_q)
        key.writerow(key_cols)
        qs.writerow(["id", "type", "template", "question", "expected_tool", "scope"])
        for i, s in enumerate(storms, start=1):
            check_id = f"L-{i:02d}"
            phrasing = "direct" if i % 2 else "natural"
            question = (DIRECT if phrasing == "direct" else NATURAL).format(id=s["event_id"])
            # a storm with no prediction can be answered by calling the model tool and saying there
            # is none, or by refusing, so either counts as the right tool (same rule as Type 6)
            expected = "LightGBM or none" if s["group"] == "no_prediction" else "LightGBM"
            key.writerow([check_id, s["event_id"], s["group"], s["grp_type"], s["state"], s["cz_name"], s["year"],
                          s["predicted_label"]] + [s[p] for p in PROBS] + [s["true_label"], phrasing, args.scope])
            qs.writerow([check_id, "severity_check", phrasing, question, expected, args.scope])

    print(f"Picked {len(storms)} storms ({args.scope}). Saved storms.csv and questions.csv in {HERE}")
    for s in storms:
        print(f"  {s['group']:14} {s['event_id']:>8}  {s['grp_type']:<22} {s['predicted_label'] or '-':<12} true: {s['true_label'] or '-'}")


if __name__ == "__main__":
    main()
