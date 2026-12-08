"""
No-tools baseline (RQ1, condition 1).

Sends each practice question to Claude and Llama with no database and no tools,
and saves their answers so we can grade them by hand.

How to run (from the repo folder):
    python eval/baseline_no_tools.py                    # both models, all questions
    python eval/baseline_no_tools.py --models claude    # just Claude
    python eval/baseline_no_tools.py --models llama     # just Llama
    python eval/baseline_no_tools.py --limit 2          # quick test, saves to results/test_*
    python eval/baseline_no_tools.py --ids P2-03,P5-01  # rerun certain questions
    python eval/baselinescript.py --questions eval/questions/test.csv --name test_no_tools   # the 120 test questions

The prompt gives the same instructions the agent will get, just with no tools.

Reads:  eval/questions/practice.csv  and  .env (ANTHROPIC_API_KEY)
Saves:  results/baseline_no_tools.jsonl  (every answer, exactly as given)
        results/baseline_grades.csv      (grading sheet: fill in score + hallucination)
"""
import argparse                          # reads --models, --limit, --ids
import csv                               # reads the questions, writes the grading sheet
import json                              # writes the raw answers file
import os                                # reads settings from .env
import sys                               # lets us stop the script with a message
import time                              # timing and waiting between retries
from datetime import datetime, timezone  # timestamp for each answer
from pathlib import Path                 # file paths

import anthropic                         # Claude API library
import requests                          # talks to Ollama (Llama)
from dotenv import load_dotenv           # loads the .env file

# ----- File locations -----
ROOT = Path(__file__).resolve().parent.parent                    # the repo folder (one up from eval/)
QUESTIONS_CSV = ROOT / "eval" / "questions" / "practice.csv"     # the 30 questions
RESULTS_DIR = ROOT / "results"                                   # where answers get saved

# ----- Settings (same for both models, write these in the report) -----
# Same instructions the agent will get, just without any tools. The place changes with the
# question's scope (texas or national) the same way it does in the agent, so the only real
# difference between this test and the agent is still the tools
PLACES = {"texas": "Texas", "national": "the United States"}


def prompt_for(scope):
    return ("You are a storm data assistant. Answer questions about the NOAA NCEI "
            f"Storm Events Database for {PLACES[scope]}, 1996 to 2024. Be specific: give the "
            "numbers, dates, places and NCEI event IDs the question asks for.")
MAX_TOKENS = 4096          # longest answer allowed
LLAMA_TEMPERATURE = 0      # 0 = most consistent answers
LLAMA_SEED = 42            # fixed seed so Llama gives the same answer each run
CLAUDE_TEMPERATURE = 1.0   # Claude doesn't let us set this, so it's its default

load_dotenv(ROOT / ".env")                                        # load the API key and settings
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")     # Claude model (default if not in .env)
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")           # Llama model (default if not in .env)
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")    # where Ollama runs on this PC


def ask_claude(question, prompt):
    """Sends the question to Claude and returns the answer."""
    client = anthropic.Anthropic()                      # connect using the API key from .env
    r = client.messages.create(                         # send the question
        model=CLAUDE_MODEL,                             # which Claude model
        max_tokens=MAX_TOKENS,                          # answer length limit
        system=prompt,                                  # the instructions
        messages=[{"role": "user", "content": question}],  # the question itself
    )
    text = "".join(b.text for b in r.content if b.type == "text")  # pull the text out of the reply
    return {
        "answer": text,                                 # what Claude said
        "model": r.model,                               # exact model version that answered
        "stop_reason": r.stop_reason,                   # "end_turn" = finished, "max_tokens" = cut off
        "input_tokens": r.usage.input_tokens,           # size of the question (for cost)
        "output_tokens": r.usage.output_tokens,         # size of the answer (for cost)
        "temperature": CLAUDE_TEMPERATURE,
        "seed": None,                                   # Claude has no seed
    }


def ask_llama(question, prompt):
    """Sends the question to Llama (running locally in Ollama) and returns the answer."""
    body = {
        "model": OLLAMA_MODEL,                          # which Llama model
        "stream": False,                                # get the whole answer at once
        "options": {"temperature": LLAMA_TEMPERATURE,   # same settings every time
                    "num_predict": MAX_TOKENS,          # answer length limit
                    "seed": LLAMA_SEED},
        "messages": [
            {"role": "system", "content": prompt},         # the instructions
            {"role": "user", "content": question},         # the question itself
        ],
    }
    r = requests.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=600)  # send it (wait up to 10 min)
    r.raise_for_status()                                # turn an HTTP error into a Python error
    d = r.json()                                        # read the reply
    return {
        "answer": d["message"]["content"],              # what Llama said
        "model": d.get("model", OLLAMA_MODEL),          # model that answered
        "stop_reason": d.get("done_reason", ""),        # "stop" = finished, "length" = cut off
        "input_tokens": d.get("prompt_eval_count"),     # size of the question
        "output_tokens": d.get("eval_count"),           # size of the answer
        "temperature": LLAMA_TEMPERATURE,
        "seed": LLAMA_SEED,
    }


MODELS = {"claude": ask_claude, "llama": ask_llama}    # model name -> function that asks it


def ask_with_retries(ask, question, prompt, tries=3):
    """Asks the model, trying again (after 2s, then 4s) if something goes wrong.
    Returns (result, error). If every try fails, result is None."""
    for attempt in range(1, tries + 1):                 # try up to 3 times
        try:
            return ask(question, prompt), ""            # worked: return the answer, no error
        except Exception as e:
            error = f"{type(e).__name__}: {e}"          # save what went wrong
            if attempt < tries:                         # still have tries left
                print(f"    try {attempt} failed, retrying... ({type(e).__name__})")
                time.sleep(2 * attempt)                 # wait 2s, then 4s
    return None, error                                  # every try failed


def load_questions(path=QUESTIONS_CSV):
    """Reads the question csv (questions only, no gold answers)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [row for row in csv.DictReader(f) if row["id"].strip()]  # skip blank rows


def main():
    # Read the options typed after the script name
    parser = argparse.ArgumentParser(description="No-tools baseline (RQ1, condition 1).")
    parser.add_argument("--models", default="claude,llama", help="claude, llama, or claude,llama")
    parser.add_argument("--limit", type=int, help="only the first N questions (test run)")
    parser.add_argument("--ids", help="only these question ids, e.g. P2-03,P5-01")
    parser.add_argument("--questions", default=str(QUESTIONS_CSV), help="question csv, e.g. eval/questions/test.csv")
    parser.add_argument("--scope", default="texas", choices=list(PLACES), help="used when a question has no scope column")
    parser.add_argument("--name", help="name for the results files so a new run never gets added into an old one")
    args = parser.parse_args()
    condition = "no_tools"                                       # later: "sql_agent"

    # Make sure the model names are ones we know
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    for m in models:
        if m not in MODELS:
            sys.exit(f"Unknown model '{m}'. Use claude, llama, or claude,llama.")

    # Check the API key before sending anything
    if "claude" in models and not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is missing. Add it to the .env file in the repo folder.")

    # Load the questions (and pick some if --ids or --limit was used)
    questions = load_questions(args.questions)
    if args.ids:
        wanted = [i.strip() for i in args.ids.split(",")]           # e.g. ["P2-03", "P5-01"]
        questions = [q for q in questions if q["id"] in wanted]     # keep only those
    if args.limit:
        questions = questions[: args.limit]                         # keep only the first N
    print(f"Running {len(questions)} questions on: {', '.join(models)}")

    # Test runs (--limit) save to separate test_ files
    prefix = "test_" if args.limit else ""
    RESULTS_DIR.mkdir(exist_ok=True)                                # make results/ if it's missing
    answers_path = RESULTS_DIR / (f"{args.name}.jsonl" if args.name else f"{prefix}baseline_no_tools.jsonl")
    grades_path = RESULTS_DIR / (f"{args.name}_grades.csv" if args.name else f"{prefix}baseline_grades.csv")
    new_sheet = not grades_path.exists()                            # first run? then add the header row

    errors = 0                                                      # count failed questions
    # Open both files in "a" (append) mode so earlier runs are never erased
    # (utf-8-sig on a new sheet so Excel shows special characters correctly)
    with open(answers_path, "a", encoding="utf-8") as answers_file, \
         open(grades_path, "a", encoding="utf-8-sig" if new_sheet else "utf-8", newline="") as grades_file:
        grades = csv.writer(grades_file)
        if new_sheet:
            grades.writerow(["id", "type", "model", "answer", "score", "hallucination", "notes"])

        # Send every question to each model, one model at a time
        for name in models:
            print(f"\n== {name} ==")
            for i, q in enumerate(questions, start=1):
                scope = (q.get("scope") or args.scope).strip().lower()  # texas or national for this question
                prompt = prompt_for(scope)
                start = time.time()                                      # start the timer
                result, error = ask_with_retries(MODELS[name], q["question"], prompt)  # ask the model
                seconds = round(time.time() - start, 1)                  # how long it took
                result = result or {}                                    # empty if it failed

                # Everything we save about this answer
                record = {
                    "id": q["id"],
                    "type": q["type"],
                    "template": q.get("template", ""),
                    "model": result.get("model", CLAUDE_MODEL if name == "claude" else OLLAMA_MODEL),
                    "question": q["question"],
                    "answer": result.get("answer", ""),
                    "error": error,                                      # empty if it worked
                    "stop_reason": result.get("stop_reason", ""),
                    "input_tokens": result.get("input_tokens"),
                    "output_tokens": result.get("output_tokens"),
                    "seconds": seconds,
                    "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "temperature": result.get("temperature"),
                    "seed": result.get("seed"),
                    "max_tokens": MAX_TOKENS,
                    "system_prompt": prompt,
                    "scope": scope,
                    "condition": condition,                              # later: "sql_agent"
                }
                answers_file.write(json.dumps(record, ensure_ascii=False) + "\n")  # one line per answer

                # Add a row to the grading sheet (score + hallucination left blank for us)
                notes = ""
                if record["stop_reason"] in ("max_tokens", "length"):   # answer hit the length limit
                    notes = "answer was cut off"
                answer_cell = f"ERROR: {error}" if error else record["answer"]
                grades.writerow([q["id"], q["type"], record["model"], answer_cell, "", "", notes])

                # Print progress
                if error:
                    errors += 1
                    print(f"  [{i}/{len(questions)}] {q['id']}  ERROR  {error}")
                else:
                    print(f"  [{i}/{len(questions)}] {q['id']}  {seconds}s  {record['stop_reason']}")

    # Final summary
    print(f"\nDone. {errors} error(s)." + ("  Rerun those with --ids before grading." if errors else ""))
    print(f"Answers:       {answers_path}")
    print(f"Grading sheet: {grades_path}")


if __name__ == "__main__":
    main()                                                              # run the script