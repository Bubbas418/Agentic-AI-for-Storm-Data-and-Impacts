

"""
Storm agent (M4): answers questions based on the storm data table, by
calling the tools that are created below.

The model (Claude through the API or Llama through Ollama) will receive the
question, the baseline prompt and 3 rules, and the whole selection of tools.
It should decide which tools to call, and this code will run that tool on
the database and send back the rows, and this will repeat until the model
gives a complete answer that it can justify with the data.

Tools the model has access to:
    run_sql           runs a sql query the model writes based on the question (read only)
    find_patterns     Michael's Apriori results: storm types that happen together
    find_outliers     Michael's Isolation Forest results: unusual storms that fall outside the norm
    predict_severity  Michael's LightGBM predictions for the 2023 and 2024 storms
    read_mistake_log  past mistakes and fixes (only when the mistake log is turned on)

Reads .env: SUPABASE_DB_URL, ANTHROPIC_API_KEY.
"""
import argparse                          # reads what we type after the command, like --model llama
import json                              # the tool inputs and results travel as JSON
import os
import re                                # for searching text with patterns, used to find the event ids
import time                              # timer for how long each question takes
from datetime import date, datetime      # dates have to be turned into text before the model gets them
from decimal import Decimal
from pathlib import Path

import requests                          # how the code talks to Ollama on my PC
from dotenv import load_dotenv           # loads the .env file with all of our api keys

ROOT = Path(__file__).resolve().parent.parent           # goes up two folders to get to the repo folder
MISTAKE_LOG = ROOT / "agent" / "mistake_log.md"         # where the mistake log is saved
load_dotenv(ROOT / ".env")                              # loads the keys and settings once at the start


# The settings (these go in the report)
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")   # same claude sonnet 5.5 model as the baseline
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "16384"))  # Llama's memory, the default (2 to 4K) is too small once the tool results come back
MAX_TOKENS = 4096          # 4096 so the replies don't get cut off like in the first baseline run
LLAMA_TEMPERATURE = 0      # same as the baseline
LLAMA_SEED = 42            # same as the baseline
CLAUDE_TEMPERATURE = 1.0
MAX_TOOL_CALLS = 10        # the agent stops after 10 tool calls so it can't loop forever
MAX_ROWS = 100             # only 100 rows get sent back to the model at a time
MAX_CELL_CHARS = 300       # long narratives get cut at 300 characters
QUERY_TIMEOUT_MS = 20000   # the timeout timer is 20 seconds


# Same instructions as the baseline test plus the three agent rules, this way
# the only real difference between the tests is the tools
BASE_PROMPT = (
    "You are a storm data assistant. Answer questions about the NOAA NCEI "
    "Storm Events Database for Texas, 1996 to 2024. Be specific: give the "
    "numbers, dates, places and NCEI event IDs the question asks for."
)
AGENT_RULES = (
    "\n\nRules:\n"
    "1. Cite the NCEI event IDs behind every answer.\n"
    "2. If you cannot answer the question with the data, refuse and give the reason.\n"
    "3. Do not claim any fact that your tool results do not support."
)
ONESHOT_RULE = (
    "\n4. Call run_sql exactly once with a single query, then answer from its result."  # this is the one shot rule, the agent can only write exactly one sql query
)


# The descriptions of each tool, the model only knows what a tool does and
# when to use it from what we write here
RUN_SQL_DESCRIPTION = """Run ONE read-only SQL SELECT query (PostgreSQL) on the table storm_clean and get the rows back.
storm_clean holds NOAA NCEI Storm Events for TEXAS ONLY, 1996 to 2024, one row per event (125,419 rows).

Columns:
- event_id (cite this), episode_id (storm system; many events share one)
- state (always TEXAS for now), state_fips (48), cz_type (C = county, Z = forecast zone, M = marine), cz_fips, cz_name (UPPERCASE name, e.g. 'DALLAS', 'TARRANT'), wfo (NWS office, e.g. FWD, HGX)
- year, month (1-12), begin_timestamp, end_timestamp (LOCAL STANDARD time, not UTC), cz_timezone
- begin_lat, begin_lon, end_lat, end_lon, begin_location, end_location (nearest town), has_location
- event_type (e.g. 'Hail', 'Thunderstorm Wind', 'Tornado', 'Flash Flood', 'Flood', 'Drought', 'Excessive Heat', 'Heat', 'Wildfire', 'Winter Storm', 'Waterspout', 'Lightning')
- source (who reported it), flood_cause, event_narrative, episode_narrative
- magnitude: hail = stone size in INCHES; wind = speed in KNOTS; NULL for other types
- magnitude_type: MG/MS measured, EG/ES estimated (wind only)
- tor_length (miles), tor_width (yards), tornado_scale (0-5; F-scale before Feb 2007, EF after; NULL = unrated)
- injuries_direct, injuries_indirect, deaths_direct, deaths_indirect
- damage_property_usd, damage_crops_usd, damage_total_usd (dollars of that year). NULL = not reported, 0 = reported as $0.
- severity, severity_sensitivity (none / minor / significant / severe labels)

Tips: heat and drought are recorded by forecast zone (cz_type = 'Z'), so a county name can match a zone too.
For top-N lists use ORDER BY ... FETCH FIRST n ROWS WITH TIES. Only storm_clean can be queried with this tool."""

# The tools. Each one has a name, a description the model reads, and a schema
# which is the shape of the inputs it has to fill in when it calls the tool
TOOLS = [
    {
        "name": "run_sql",
        "description": RUN_SQL_DESCRIPTION,
        "schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "One SELECT (or WITH ... SELECT) statement on storm_clean."}},
            "required": ["query"],
        },
    },
    {
        "name": "find_patterns",
        "description": (
            "Look up storm types that happen together in the same storm episode, from Apriori pattern mining "
            "over 23,608 Texas episodes (min support 0.01, min confidence 0.30). "
            "kind='rules' returns rules like {Hail, Lightning} -> {Thunderstorm Wind} with support, confidence, lift "
            "and episode_count; kind='combinations' returns frequent sets of storm types with support and episode_count. "
            "Optionally filter to rules or sets that include one event type."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["rules", "combinations"]},
                "event_type": {"type": "string", "description": "Optional, e.g. 'Tornado'."},
                "limit": {"type": "integer", "description": "How many to return (default 10)."},
            },
            "required": ["kind"],
        },
    },
    # the last sentence of this description matters because our outlier questions
    # ask for 3 standard deviations, which is a sql calculation and not the
    # Isolation Forest, so it will push the agent to use run_sql for those
    {
        "name": "find_outliers",
        "description": (
            "Look up storms flagged as unusual by an Isolation Forest (200 trees, 1% contamination) scored on "
            "damage (log scale), deaths, injuries and duration in hours. 914 of 91,357 scored storms are flagged. "
            "All storm types are scored together, so long zone events such as droughts are often flagged. "
            "Returns event_id, event_type, county or zone, date, damage, deaths, injuries, hours, anomaly_score "
            "and anomaly_rank (1 = most unusual). Give event_id to check one storm's score and rank. "
            "This is the model's own definition of unusual; it is not a standard-deviation rule."
        ),
        "schema": {
            "type": "object",
            "properties": {
                "event_type": {"type": "string", "description": "Optional, e.g. 'Flash Flood'."},
                "year_from": {"type": "integer"},
                "year_to": {"type": "integer"},
                "event_id": {"type": "integer", "description": "Optional: check one storm."},
                "limit": {"type": "integer", "description": "How many to return (default 10)."},
            },
        },
    },
    {
        "name": "predict_severity",
        "description": (
            "Get the LightGBM severity prediction for one storm by event_id. The model uses only what is known "
            "before a storm hits (event type, magnitude, magnitude type, county or zone, month) and predicts "
            "none / minor / significant / severe with a probability for each. Predictions are stored only for "
            "2023 and 2024 storms that have a severity label. Present a prediction as a chance, not a fact."
        ),
        "schema": {
            "type": "object",
            "properties": {"event_id": {"type": "integer"}},
            "required": ["event_id"],
        },
    },
    {
        "name": "read_mistake_log",
        "description": (
            "Read the mistake log: past questions this agent got wrong, which tool it chose, which tool was "
            "expected, what went wrong and the fix. Check it before answering when unsure which tool to use."
        ),
        "schema": {"type": "object", "properties": {}},
    },
]

# which tools the agent gets in each test. the mistake log is not in here because
# it gets added on top of any test when we run it with --mistake-log
CONDITIONS = {
    "agent": ["run_sql", "find_patterns", "find_outliers", "predict_severity"],
    "agent_sql_only": ["run_sql"],
    "oneshot_sql": ["run_sql"],
}


# The database connection
# Connects to our Supabase database in read only mode, so even if the agent
# writes a query that tries to change or delete something the database will refuse it.
# If there is no Supabase link it will use a local DuckDB file instead, which is
# how the code was tested without the real data.
class StormDB:

    def __init__(self):
        url = os.getenv("SUPABASE_DB_URL")
        path = os.getenv("DUCKDB_PATH")
        if url:
            import psycopg
            # prepare_threshold=None is needed because the Supabase pooler can't handle prepared statements
            self.conn = psycopg.connect(url, prepare_threshold=None)
            self.conn.read_only = True
            with self.conn.cursor() as cur:
                cur.execute(f"SET statement_timeout = {QUERY_TIMEOUT_MS}")  # it will cancel any query that runs longer than 20 seconds
            self.conn.commit()
            self.kind, self.ph = "postgres", "%s"   # ph is the placeholder that each database will use for values in a query
        elif path:
            import duckdb
            self.conn = duckdb.connect(path, read_only=True)
            self.kind, self.ph = "duckdb", "?"
        else:
            raise SystemExit("Set SUPABASE_DB_URL in .env (or DUCKDB_PATH for a local test database).")

    # runs one query and gives back the column names, the rows, and if there were
    # more rows than we send. grabbing 101 rows means if it gets 101 it knows there
    # were more than 100, then it only keeps 100
    def query(self, sql, params=None):
        if self.kind == "postgres":
            try:
                with self.conn.cursor() as cur:
                    cur.execute(sql, params)
                    cols = [d.name for d in cur.description] if cur.description else []
                    rows = cur.fetchmany(MAX_ROWS + 1) if cur.description else []
            finally:
                self.conn.rollback()   # ends the read only transaction every time, even if the query failed, so the next one still works
        else:
            cur = self.conn.execute(sql, params or [])
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(MAX_ROWS + 1) if cur.description else []
        return cols, rows[:MAX_ROWS], len(rows) > MAX_ROWS

    # checks which event ids from an answer actually exist in storm_clean,
    # this is how we catch made up event ids like the ones Llama gave in the baseline
    def existing_event_ids(self, ids):
        if not ids:
            return []
        marks = ", ".join([self.ph] * len(ids))
        _, rows, _ = self.query(f"SELECT event_id FROM storm_clean WHERE event_id IN ({marks})", list(ids))
        return sorted(int(r[0]) for r in rows)


# JSON can't hold dates or Decimal numbers, so this will change them into text and
# normal numbers before they get sent to the model, and it will also cut the long
# narratives down so one storm doesn't take up the whole reply
def to_text(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
        return value[:MAX_CELL_CHARS] + "...[cut]"
    return value


# puts the result table into the JSON the model reads, with a note if the
# rows were cut off so the model knows to narrow its query
def rows_to_json(cols, rows, cut, note=None):
    out = {"columns": cols, "rows": [[to_text(v) for v in r] for r in rows], "row_count": len(rows)}
    if cut:
        out["note"] = f"Only the first {MAX_ROWS} rows are shown. Narrow the query or aggregate."
    if note:
        out["info"] = note
    return json.dumps(out, default=str)


# The tool functions
# These are the python functions that will actually run when the agent asks for a tool.
OTHER_TABLES = ("storm_patterns", "storm_itemsets", "storm_outliers", "storm_predictions", "storm_model_metrics")


# Tool 1: run_sql, the one read only SELECT the agent can use on storm_clean.
# The agent will write the query itself based on the question, the code only checks it
# and runs it. The checks make sure it is one statement, that it only reads, and
# that it only uses storm_clean so the agent will have to use the other tools for
# Michael's tables, otherwise tool accuracy wouldn't mean anything
def run_sql(db, query):
    sql = re.sub(r"--[^\n]*", "", query).strip().rstrip(";").strip()  # takes out sql comments and the ; at the end
    if ";" in sql:
        raise ValueError("Send exactly one statement (no ';' in the middle).")
    if not re.match(r"(?is)^(select|with)\b", sql):
        raise ValueError("Only SELECT queries are allowed.")
    if any(t in sql.lower() for t in OTHER_TABLES):
        raise ValueError("run_sql only reads storm_clean. Use find_patterns, find_outliers or predict_severity for the other tables.")
    cols, rows, cut = db.query(sql)
    return rows_to_json(cols, rows, cut)


# Tool 2: find_patterns, it looks up our Apriori results, either the rules
# (like hail and lightning leads to thunderstorm wind) or the combinations of storm
# types that show up together the most. The agent can filter it to one event type
def find_patterns(db, kind="rules", event_type=None, limit=10):
    limit = max(1, min(int(limit or 10), 50))   # limit stays between 1 and 50
    params = []
    if kind == "combinations":
        sql = "SELECT itemset, size, support, episode_count FROM storm_itemsets WHERE size >= 2"
        if event_type:
            sql += f" AND itemset ILIKE {db.ph}"
            params.append(f"%{event_type}%")
        sql += " ORDER BY support DESC LIMIT " + str(limit)
    else:
        sql = ("SELECT rule_rank, antecedents, consequents, support, confidence, lift, episode_count "
               "FROM storm_patterns")
        if event_type:
            sql += f" WHERE antecedents ILIKE {db.ph} OR consequents ILIKE {db.ph}"
            params += [f"%{event_type}%", f"%{event_type}%"]
        sql += " ORDER BY lift DESC, confidence DESC LIMIT " + str(limit)
    cols, rows, cut = db.query(sql, params or None)
    return rows_to_json(cols, rows, cut, note="Counts are storm episodes (23,608 Texas episodes in total).")


# Tool 3: find_outliers, it looks up the storms our Isolation Forest flagged as
# unusual and joins them to storm_clean so the agent will also get the county and the date.
# If the agent gives one event id it will show that storm even if it wasn't flagged, so
# it can check its score and rank
def find_outliers(db, event_type=None, year_from=None, year_to=None, event_id=None, limit=10):
    limit = max(1, min(int(limit or 10), 50))
    where, params = [], []
    if event_id is not None:
        where.append(f"o.event_id = {db.ph}")
        params.append(int(event_id))
    else:
        where.append("o.is_outlier")
    if event_type:
        where.append(f"o.event_type ILIKE {db.ph}")
        params.append(event_type)
    if year_from is not None:
        where.append(f"o.year >= {db.ph}")
        params.append(int(year_from))
    if year_to is not None:
        where.append(f"o.year <= {db.ph}")
        params.append(int(year_to))
    sql = ("SELECT o.event_id, o.event_type, o.year, c.cz_name, c.begin_timestamp, o.damage_total_usd, "
           "o.deaths, o.injuries, o.duration_hours, o.anomaly_score, o.anomaly_rank, o.is_outlier "
           "FROM storm_outliers o JOIN storm_clean c ON c.event_id = o.event_id "
           "WHERE " + " AND ".join(where) + " ORDER BY o.anomaly_rank LIMIT " + str(limit))
    cols, rows, cut = db.query(sql, params or None)
    note = None
    if event_id is not None and not rows:
        note = "This storm was not scored (it has no reported damage or no valid duration)."
    return rows_to_json(cols, rows, cut, note=note)


# Tool 4: predict_severity, gets the stored LightGBM prediction for one storm.
# These are only saved for the 2023 and 2024 test storms, so for anything else it will
# tell the agent there is no prediction instead of making one up
def predict_severity(db, event_id):
    sql = ("SELECT p.event_id, c.event_type, c.cz_name, c.begin_timestamp, p.predicted_label, "
           "p.prob_none, p.prob_minor, p.prob_significant, p.prob_severe, p.true_label "
           f"FROM storm_predictions p JOIN storm_clean c ON c.event_id = p.event_id WHERE p.event_id = {db.ph}")
    cols, rows, cut = db.query(sql, [int(event_id)])
    if not rows:
        return json.dumps({"info": "No stored prediction. Predictions exist only for labeled 2023 and 2024 storms."})
    return rows_to_json(cols, rows, cut, note="true_label is what actually happened; predicted_label used only pre-storm information.")


# Tool 5: read_mistake_log, gives the agent the mistake log file as text so it
# can see what it got wrong before and the fix
def read_mistake_log(db):
    if not MISTAKE_LOG.exists():
        return json.dumps({"info": "The mistake log is empty."})
    return json.dumps({"mistake_log": MISTAKE_LOG.read_text(encoding="utf-8")})


# matches the tool name the agent asks for to the python function
TOOL_FUNCTIONS = {
    "run_sql": run_sql,
    "find_patterns": find_patterns,
    "find_outliers": find_outliers,
    "predict_severity": predict_severity,
    "read_mistake_log": read_mistake_log,
}


# Every tool the agent calls goes through here. If something goes wrong, like a bad
# sql query or a wrong input, the error gets sent back to the agent as text instead of
# crashing, so the agent can see what it did wrong and try again
def call_tool(db, name, args):
    if name not in TOOL_FUNCTIONS:
        return json.dumps({"error": f"Unknown tool '{name}'."}), True
    try:
        return TOOL_FUNCTIONS[name](db, **(args or {})), False
    except TypeError as e:
        return json.dumps({"error": f"Bad inputs for {name}: {e}"}), True
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {str(e)[:400]}"}), True


# the tools a test is allowed to use, plus the mistake log if it is turned on
def tool_list(condition, mistake_log):
    names = list(CONDITIONS[condition])
    if mistake_log:
        names.append("read_mistake_log")
    return [t for t in TOOLS if t["name"] in names]


# puts the prompt together, only the one shot test gets rule 4. When the mistake log
# is on, the whole log gets put right into the prompt so the agent always sees it,
# because Llama would skip the read_mistake_log tool even when told to call it first
def system_prompt(condition, mistake_log=False):
    prompt = BASE_PROMPT + AGENT_RULES + (ONESHOT_RULE if condition == "oneshot_sql" else "")
    if mistake_log and MISTAKE_LOG.exists():
        prompt += ("\n\nMistakes this agent made before and how to fix them. "
                   "Follow these fixes:\n\n" + MISTAKE_LOG.read_text(encoding="utf-8"))
    return prompt


# Claude
_claude = None


# This is the agent loop for Claude. It will send the question, the prompt and the tools,
# and if Claude asks for a tool it will run it and send the result back, and it will keep
# going until Claude answers without asking for a tool. Every tool call will get saved
# in steps so we can see exactly what the agent did for each question
def ask_claude(db, question, condition="agent", mistake_log=False):
    global _claude
    import anthropic
    if _claude is None:
        _claude = anthropic.Anthropic()   # needs the ANTHROPIC_API_KEY from .env
    tools = [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]}
             for t in tool_list(condition, mistake_log)]
    messages = [{"role": "user", "content": question}]
    steps, usage = [], {"input_tokens": 0, "output_tokens": 0}
    stop = ""
    for turn in range(MAX_TOOL_CALLS + 1):
        kwargs = dict(model=CLAUDE_MODEL, max_tokens=MAX_TOKENS, system=system_prompt(condition,mistake_log),
                      tools=tools, messages=messages)
        # for the one shot test, after the first query the tools will get turned off so
        # Claude will have to answer from that one result
        if condition == "oneshot_sql" and steps:
            kwargs["tool_choice"] = {"type": "none"}
        r = _claude.messages.create(**kwargs)
        usage["input_tokens"] += r.usage.input_tokens
        usage["output_tokens"] += r.usage.output_tokens
        stop = r.stop_reason
        calls = [b for b in r.content if b.type == "tool_use"]
        answer = "".join(b.text for b in r.content if b.type == "text").strip()
        if not calls:                        # no tool request means this is the final answer
            return answer, steps, usage, stop, r.model
        if len(steps) >= MAX_TOOL_CALLS:     # still asking for tools after 10 calls so we stop it here
            return answer, steps, usage, "too_many_tool_calls", r.model
        messages.append({"role": "assistant", "content": r.content})   # Claude's turn has to be kept exactly how it was so it remembers what it asked for
        results = []
        for c in calls:
            output, is_error = call_tool(db, c.name, c.input)
            steps.append({"tool": c.name, "input": c.input, "error": is_error, "result": output[:2000]})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": output, "is_error": is_error})
        messages.append({"role": "user", "content": results})
    return "", steps, usage, "too_many_tool_calls", CLAUDE_MODEL


# Llama (Ollama)

# Llama 3.1 sometimes will write the tool call as text like {"name": "run_sql", "parameters": {...}}
# instead of actually calling the tool, so this will find that text and turn it into a real call
def parse_text_tool_call(text, allowed):
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    name = obj.get("name") if isinstance(obj, dict) else None
    if name in allowed:
        return {"function": {"name": name, "arguments": obj.get("parameters") or obj.get("arguments") or {}}}
    return None


# This is the same agent loop but for Llama running in Ollama on my PC. It will get the
# same prompt and the same tools as Claude so the comparison between them is fair,
# the only difference is the format Ollama wants things in
def ask_llama(db, question, condition="agent", mistake_log=False):
    tool_specs = tool_list(condition, mistake_log)
    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                               "parameters": t["schema"]}} for t in tool_specs]
    allowed = {t["name"] for t in tool_specs}
    messages = [{"role": "system", "content": system_prompt(condition, mistake_log)},
                {"role": "user", "content": question}]
    steps, usage = [], {"input_tokens": 0, "output_tokens": 0}
    stop, model = "", OLLAMA_MODEL
    for turn in range(MAX_TOOL_CALLS + 1):
        body = {"model": OLLAMA_MODEL, "stream": False, "messages": messages,
                "options": {"temperature": LLAMA_TEMPERATURE, "seed": LLAMA_SEED,
                            "num_predict": MAX_TOKENS, "num_ctx": OLLAMA_NUM_CTX}}
        if not (condition == "oneshot_sql" and steps):   # in the one shot test the tools stop being sent after the first query
            body["tools"] = tools
        r = requests.post(f"{OLLAMA_URL}/api/chat", json=body, timeout=900)
        r.raise_for_status()
        d = r.json()
        msg = d["message"]
        usage["input_tokens"] += d.get("prompt_eval_count") or 0
        usage["output_tokens"] += d.get("eval_count") or 0
        stop, model = d.get("done_reason", ""), d.get("model", OLLAMA_MODEL)
        calls = msg.get("tool_calls") or []
        if not calls and "tools" in body:
            text_call = parse_text_tool_call(msg.get("content"), allowed)
            calls = [text_call] if text_call else []
        if not calls:
            return (msg.get("content") or "").strip(), steps, usage, stop, model
        if len(steps) >= MAX_TOOL_CALLS:
            return (msg.get("content") or "").strip(), steps, usage, "too_many_tool_calls", model
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            name = c["function"]["name"]
            args = c["function"].get("arguments") or {}
            if isinstance(args, str):   # some versions of Ollama send the inputs as text, so they get turned back into JSON
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            if name not in allowed:
                output, is_error = json.dumps({"error": f"Tool '{name}' is not available."}), True
            else:
                output, is_error = call_tool(db, name, args)
            steps.append({"tool": name, "input": args, "error": is_error, "result": output[:2000]})
            messages.append({"role": "tool", "content": output, "tool_name": name})
    return "", steps, usage, "too_many_tool_calls", model


MODELS = {"claude": ask_claude, "llama": ask_llama}


# Looks for numbers in the answer that look like event ids, which are 5 to 7 digits.
# It will skip numbers that are part of bigger numbers with commas or dollar amounts,
# so something like $1,360,000,000 won't get counted as an event id
def cited_event_ids(answer):
    return sorted({int(n) for n in re.findall(r"(?<![\d,.$])\d{5,7}(?!\d|,\d)", answer or "")})


# Asking one question
# This will let us ask the agent one question from the terminal and it prints every tool
# call it made, the sql it wrote, the answer, and which event ids were real.
# This is also what we will use for the demo
def main():
    parser = argparse.ArgumentParser(description="Ask the storm agent one question.")
    parser.add_argument("question")
    parser.add_argument("--model", default="claude", choices=list(MODELS))
    parser.add_argument("--condition", default="agent", choices=list(CONDITIONS))
    parser.add_argument("--mistake-log", action="store_true", help="give the agent the mistake log tool")
    args = parser.parse_args()

    db = StormDB()
    start = time.time()
    answer, steps, usage, stop, model = MODELS[args.model](db, args.question, args.condition, args.mistake_log)
    for i, s in enumerate(steps, start=1):
        print(f"\n--- step {i}: {s['tool']}{'  (error)' if s['error'] else ''}")
        print(json.dumps(s["input"], indent=2))
        print(s["result"][:600])
    print(f"\n=== answer ({model}, {round(time.time() - start, 1)}s, stop: {stop}) ===\n{answer}")
    ids = cited_event_ids(answer)
    if ids:
        real = db.existing_event_ids(ids)
        print(f"\nEvent IDs cited: {ids}  |  found in storm_clean: {real}")


if __name__ == "__main__":
    main()
