
"""
upload_national.py

Upload national storm tables from DuckDB to Supabase.

The existing Texas tables in Supabase are NOT changed.

Run from the repository root:

    python tools/upload_national.py --check
    python tools/upload_national.py storm_itemsets
    python tools/upload_national.py storm_patterns
    python tools/upload_national.py storm_model_metrics
    python tools/upload_national.py storm_predictions
    python tools/upload_national.py storm_outliers
    python tools/upload_national.py storm_clean

This script will not overwrite existing Supabase tables.
"""

import argparse
import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv


DATA_DIR = Path.home() / "storm-data"
DB_PATH = DATA_DIR / "storm.duckdb"

# Local table -> expected number of rows
TABLES = {
    "storm_clean": 1708370,
    "storm_itemsets": 28,
    "storm_patterns": 8,
    "storm_outliers": 1139966,
    "storm_predictions": 116169,
    "storm_model_metrics": 5
}


def check_local(con):
    """Verify that our national results still exist."""

    print("\nChecking national DuckDB tables...")

    for table, expected in TABLES.items():

        count = con.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchall()[0][0]

        print(f"{table}: {count:,}")

        if count != expected:
            raise ValueError(
                f"{table} has {count:,} rows, "
                f"expected {expected:,}"
            )

    # Make sure the Texas data is still backed up
    texas = con.execute("""
        SELECT COUNT(*) FROM storm_clean_tx
    """).fetchall()[0][0]

    if texas != 125419:
        raise ValueError(
            "Texas snapshot row count is incorrect."
        )

    print("Texas backup verified.")
    print("All national tables verified.")


def connect_supabase(con, db_url):
    """Connect DuckDB to the Supabase PostgreSQL database."""

    print("\nLoading PostgreSQL extension...")

    con.execute("INSTALL postgres")
    con.execute("LOAD postgres")

    # Escape single quotes if the URL contains any
    safe_url = db_url.replace("'", "''")

    # Never print the database connection string
    con.execute(
        f"ATTACH '{safe_url}' AS supa (TYPE postgres)"
    )

    print("Connected to Supabase.")


def remote_exists(con, table):
    """Check whether a table already exists in Supabase."""

    count = con.execute("""
        SELECT COUNT(*)
        FROM duckdb_tables()
        WHERE database_name = 'supa'
          AND schema_name = 'public'
          AND table_name = ?
    """, [table]).fetchall()[0][0]

    return count > 0


def upload_table(con, table):
    """Copy one national table without overwriting Texas."""

    expected = TABLES[table]

    # National tables get separate names
    remote_name = table + "_national"

    print("\n----------------------------------------")
    print("Local table:", table)
    print("Supabase table:", remote_name)

    local_count = con.execute(
        f"SELECT COUNT(*) FROM {table}"
    ).fetchall()[0][0]

    if local_count != expected:
        raise ValueError(
            f"Local count mismatch for {table}"
        )

    # Never silently replace an existing table
    if remote_exists(con, remote_name):
        print("Table already exists in Supabase.")
        print("No changes made.")
        print("Use --verify to check its row count.")
        return

    print(f"Uploading {local_count:,} rows...", flush=True)

    # Existing Texas tables have different names,
    # so they remain untouched.
    con.execute(f"""
        CREATE TABLE supa.public.{remote_name} AS
        SELECT * FROM {table}
    """)

    print("Checking uploaded row count...", flush=True)

    remote_count = con.execute(f"""
        SELECT COUNT(*)
        FROM supa.public.{remote_name}
    """).fetchall()[0][0]

    print(f"Local rows: {local_count:,}")
    print(f"Supabase rows: {remote_count:,}")

    if remote_count != local_count:
        raise ValueError(
            f"Upload row count mismatch for {remote_name}"
        )

    print("SUCCESS: Row counts match.")
    print("Saved:", remote_name)


def verify_remote(con, table):
    """Check a national table that was already uploaded."""

    remote_name = table + "_national"

    if not remote_exists(con, remote_name):
        print("Remote table does not exist:", remote_name)
        return

    count = con.execute(f"""
        SELECT COUNT(*)
        FROM supa.public.{remote_name}
    """).fetchall()[0][0]

    expected = TABLES[table]

    print(f"{remote_name}: {count:,} rows")

    if count != expected:
        raise ValueError(
            f"Expected {expected:,}, found {count:,}"
        )

    print("PASS: Row count matches.")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "table",
        nargs="?",
        choices=list(TABLES.keys())
    )

    parser.add_argument(
        "--check",
        action="store_true",
        help="Check local tables without uploading"
    )

    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify an existing Supabase table"
    )

    args = parser.parse_args()

    if not DB_PATH.is_file():
        raise SystemExit(
            f"Local database not found: {DB_PATH}"
        )

    # Environment file is stored in the project root
    repo_dir = Path(__file__).resolve().parent.parent

    load_dotenv(repo_dir / ".env")

    if not args.check and not args.table:
        parser.error(
            "Choose a table or use --check"
        )

    if args.verify and not args.table:
        parser.error(
            "--verify requires a table name"
        )

    db_url = os.environ.get("SUPABASE_DB_URL")

    if not args.check and not db_url:
        raise SystemExit(
            "SUPABASE_DB_URL missing from .env"
        )

    stage = "opening the local database"

    try:
        with duckdb.connect(str(DB_PATH)) as con:

            stage = "checking local tables"
            check_local(con)

            if args.check:
                print("\nReady for national uploads.")
                return

            stage = "connecting to Supabase"
            connect_supabase(con, db_url)

            if args.verify:
                stage = "verifying remote table"
                verify_remote(con, args.table)

            else:
                stage = "uploading " + args.table
                upload_table(con, args.table)

    except duckdb.Error:
        # Raw database errors sometimes contain credentials.
        raise SystemExit(
            f"Database error while {stage}. "
            "Raw error hidden to protect credentials."
        ) from None

    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
