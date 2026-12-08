"""
Runs a set of questions through the storm agent, this is how we run the tests
for RQ1 and RQ2.

It sends every question to the agent (Claude, Llama or both) for one of the test
conditions, the full agent, the agent with only the sql tool, or the one shot sql
test, and it can also turn on the mistake log. For each answer it saves every tool
call the agent made and writes a grading sheet that we fill in by hand with the
score and hallucination, the same way we graded the baseline.

It also checks two things on its own: if the first tool the agent picked was the
expected tool (tool accuracy for RQ2), and if the event ids in the answer actually
exist in the storm table.

Reads: the question csv (id, type, template, question, and expected_tool and scope if it has them).
The scope column says if a question runs on the texas or the national tables, if a question
doesn't have one it uses --scope.
Saves: results/<test>.jsonl with every step of every run, and results/<test>_grades.csv
for grading. Test runs with --limit save to test_ files so they don't mix with the real runs.
--name gives the files a new name so a new run never gets added into an old results file.
"""
import argparse
import csv                               # reads the questions and writes the grading sheet
import json
import sys
import time
from datetime import datetime, timezone  # timestamp for each answer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent              # the repo folder, one up from eval
sys.path.insert(0, str(ROOT / "agent"))                     # lets python find storm_agent.py in the agent folder
import storm_agent as agent                                # the agent and all of its tools

DEFAULT_QUESTIONS = ROOT / "eval" / "questions" / "practice.csv"
RESULTS_DIR = ROOT / "results"

# In the question sheets we write the expected tool in plain words like SQL or
# Isolation Forest, so this turns those words into the agent's actual tool names
# so we can compare them to the tool the agent picked
TOOL_ALIASES = {
    "sql": "run_sql", "database": "run_sql", "run_sql": "run_sql",
    "apriori": "find_patterns", "patterns": "find_patterns", "find_patterns": "find_patterns",
    "isolation forest": "find_outliers", "outliers": "find_outliers", "find_outliers": "find_outliers",
    "lightgbm": "predict_severity", "severity": "predict_severity", "predict_severity": "predict_severity",
    "narrative search": "search_narratives", "narratives": "search_narratives", "search_narratives": "search_narratives",
    "nws": "get_active_alerts", "live alerts": "get_active_alerts", "get_active_alerts": "get_active_alerts",
    "lightgbm live": "predict_new_storm", "predict_new_storm": "predict_new_storm",
    "none": "none",
}


# turns the expected_tool cell into a set of tool names. If a question lists two tools,
# like "SQL or Isolation Forest", either one counts, which is our grading rule. If the
# cell is blank it counts as SQL, since all 30 practice questions expect SQL
def expected_tools(text):
    text = (text or "sql").lower().replace("/", " or ").replace(",", " or ")
    names = set()
    for part in text.split(" or "):
        part = part.strip().replace("(database)", "").strip()
        names.add(TOOL_ALIASES.get(part, part))
    return names


# asks the agent the question, and if the API or Ollama fails it waits and tries again
# (2 seconds, then 4 seconds), up to 3 tries, so one bad connection doesn't ruin the run
def ask_with_retries(ask, db, question, condition, mistake_log, tries=3):
    error = ""
    for attempt in range(1, tries + 1):
        try:
            return ask(db, question, condition, mistake_log), ""
        except Exception as e:
            error = f"{type(e).__name__}: {str(e)[:300]}"
            if attempt < tries:
                print(f"    try {attempt} failed, retrying... ({type(e).__name__})")
                time.sleep(2 * attempt)
    return None, error


def main():
    # the options we can type after the command, like which models, which test, and which questions
    parser = argparse.ArgumentParser(description="Run questions through the storm agent.")
    parser.add_argument("--models", default="claude,llama", help="claude, llama, or claude,llama")
    parser.add_argument("--condition", default="agent", choices=list(agent.CONDITIONS))
    parser.add_argument("--mistake-log", action="store_true", help="give the agent the mistake log tool")
    parser.add_argument("--questions", default=str(DEFAULT_QUESTIONS), help="question CSV")
    parser.add_argument("--limit", type=int, help="only the first N questions (test run)")
    parser.add_argument("--ids", help="only these question ids, e.g. P2-03,P5-01")
    parser.add_argument("--scope", default=agent.DEFAULT_SCOPE, choices=list(agent.SCOPES),
                        help="which tables to use when a question has no scope column")
    parser.add_argument("--name", help="name for the results files, e.g. test_agent_claude")
    args = parser.parse_args()

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    for m in models:
        if m not in agent.MODELS:
            sys.exit(f"Unknown model '{m}'. Use claude, llama, or claude,llama.")

    # Loading the questions, and only keeping some of them if we used --ids or --limit
    with open(args.questions, encoding="utf-8-sig", newline="") as f:
        questions = [row for row in csv.DictReader(f) if row.get("id", "").strip()]
    if args.ids:
        wanted = [i.strip() for i in args.ids.split(",")]
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit:
        questions = questions[: args.limit]

    # The output files. Each test gets its own pair of files and both models get added
    # to the same ones like in the baseline. The files are opened in add mode so an
    # earlier run never gets erased
    name = args.name or {"agent": "agent_full"}.get(args.condition, args.condition)
    if args.mistake_log and not args.name:
        name += "_mistakelog"
    prefix = "test_" if args.limit and not args.name else ""
    RESULTS_DIR.mkdir(exist_ok=True)
    log_path = RESULTS_DIR / f"{prefix}{name}.jsonl"
    grades_path = RESULTS_DIR / f"{prefix}{name}_grades.csv"
    new_sheet = not grades_path.exists()

    db = agent.StormDB(args.scope)                           # the read only database connection
    print(f"Running {len(questions)} questions | condition: {args.condition}"
          f"{' + mistake log' if args.mistake_log else ''} | models: {', '.join(models)}")

    errors = 0
    # utf-8-sig on a new sheet is so Excel shows special characters right
    with open(log_path, "a", encoding="utf-8") as log_file, \
         open(grades_path, "a", encoding="utf-8-sig" if new_sheet else "utf-8", newline="") as grades_file:
        grades = csv.writer(grades_file)
        if new_sheet:
            grades.writerow(["id", "type", "model", "answer", "score", "hallucination", "notes",
                             "expected_tool", "first_tool", "tool_correct", "tools_called",
                             "event_ids_cited", "event_ids_not_found"])

        for model_name in models:                            # one model at a time
            print(f"\n== {model_name} ==")
            for i, q in enumerate(questions, start=1):
                # switches to the texas or national tables for this question
                db.set_scope((q.get("scope") or args.scope).strip().lower())
                start = time.time()
                result, error = ask_with_retries(agent.MODELS[model_name], db, q["question"],
                                                 args.condition, args.mistake_log)
                seconds = round(time.time() - start, 1)
                answer, steps, usage, stop, model = result if result else ("", [], {}, "", model_name)

                # Tool accuracy for RQ2, the first tool the agent called has to match the
                # expected tool. If it didn't call any tool the first tool is "none"
                expected = expected_tools(q.get("expected_tool"))
                real_steps=[s for s in steps if s["tool"] !="read_mistake_log"]
                
                first_tool = real_steps[0]["tool"] if real_steps else "none"
                tool_correct = int(first_tool in expected)

                # pulls the event ids out of the answer and checks which ones don't exist
                # in storm_clean, those are made up ids which count as a hallucination.
                # if the check itself fails we don't flag anything instead of guessing
                cited = agent.cited_event_ids(answer)
                try:
                    real = set(db.existing_event_ids(cited))
                except Exception:
                    real = set(cited)
                not_found = [e for e in cited if e not in real]

                # Everything we save about this answer, including every step the agent took
                # and the settings, so we can use it for the case studies and the report
                record = {
                    "id": q["id"], "type": q.get("type", ""), "template": q.get("template", ""),
                    "model": model, "condition": args.condition, "mistake_log": args.mistake_log, "scope": db.scope,
                    "question": q["question"], "answer": answer, "error": error,
                    "steps": steps, "expected_tool": sorted(expected), "first_tool": first_tool,
                    "tool_correct": tool_correct, "event_ids_cited": cited, "event_ids_not_found": not_found,
                    "stop_reason": stop, "input_tokens": usage.get("input_tokens"),
                    "output_tokens": usage.get("output_tokens"), "seconds": seconds,
                    "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "max_tokens": agent.MAX_TOKENS,
                    "temperature": agent.CLAUDE_TEMPERATURE if model_name == "claude" else agent.LLAMA_TEMPERATURE,
                    "seed": None if model_name == "claude" else agent.LLAMA_SEED,
                    "system_prompt": agent.system_prompt(args.condition, args.mistake_log, db.scope),
                }
                log_file.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

                # a row on the grading sheet, score and hallucination are left blank
                # for us to fill in, and the notes say if the answer got cut off
                notes = []
                if stop in ("max_tokens", "length"):
                    notes.append("answer was cut off")
                if stop == "too_many_tool_calls":
                    notes.append(f"stopped after {agent.MAX_TOOL_CALLS} tool calls")
                answer_cell = f"ERROR: {error}" if error else answer
                grades.writerow([q["id"], q.get("type", ""), model, answer_cell, "", "", "; ".join(notes),
                                 " or ".join(sorted(expected)), first_tool, tool_correct,
                                 " > ".join(s["tool"] for s in steps),
                                 " ".join(map(str, cited)), " ".join(map(str, not_found))])
                grades_file.flush()                          # saves each row right away so nothing is lost if it crashes

                if error:
                    errors += 1
                    print(f"  [{i}/{len(questions)}] {q['id']}  ERROR  {error}")
                else:
                    tools_used = " > ".join(s["tool"] for s in steps) or "no tools"
                    print(f"  [{i}/{len(questions)}] {q['id']}  {seconds}s  {stop}  tools: {tools_used}")

    print(f"\nDone. {errors} error(s)." + ("  Rerun those with --ids before grading." if errors else ""))
    print(f"Step log:      {log_path}")
    print(f"Grading sheet: {grades_path}")


if __name__ == "__main__":
    main()
