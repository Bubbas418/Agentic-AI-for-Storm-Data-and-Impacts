"""
Adds indexes to the national tables so the agent's queries stop timing out.

An index is a sorted lookup list on the side, like the index in the back of a book,
so the database can jump to (state, event type, year) instead of reading all
1.7 million rows every time. It does not add, change or delete any data.

The Supabase SQL editor gives up after a couple of minutes, which is why the
dashboard version timed out. This runs from our PC with no time limit, one index at
a time, and prints how long each one took. If it gets cut off, just run it again,
IF NOT EXISTS skips the ones that already finished.

Run:  python tools/add_indexes.py
Reads SUPABASE_DB_URL from .env
"""
import os
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# most important first, the first one covers most of the test questions
INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_national_state_type_year ON storm_clean_national (state, event_type, year)",
    "CREATE INDEX IF NOT EXISTS idx_national_event_id ON storm_clean_national (event_id)",
    "CREATE INDEX IF NOT EXISTS idx_national_type_year ON storm_clean_national (event_type, year)",
    "CREATE INDEX IF NOT EXISTS idx_national_episode ON storm_clean_national (episode_id)",
    "CREATE INDEX IF NOT EXISTS idx_national_wfo_type_year ON storm_clean_national (wfo, event_type, year)",
    "CREATE INDEX IF NOT EXISTS idx_outliers_national_event ON storm_outliers_national (event_id)",
    "CREATE INDEX IF NOT EXISTS idx_predictions_national_event ON storm_predictions_national (event_id)",
    "ANALYZE storm_clean_national",
]


def main():
    url = os.getenv("SUPABASE_DB_URL")
    if not url:
        raise SystemExit("SUPABASE_DB_URL is missing from .env")
    with psycopg.connect(url, prepare_threshold=None) as conn:
        for sql in INDEXES:
            start = time.time()
            print(f"running: {sql}", flush=True)
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL statement_timeout = 0")   # no time limit, just for this step
                    cur.execute(sql)
            print(f"  done in {round(time.time() - start)}s", flush=True)
    print("All indexes are in. The agent's queries should be fast now.")


if __name__ == "__main__":
    main()
