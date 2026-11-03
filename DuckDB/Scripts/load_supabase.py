import os
import sys
from pathlib import Path

import duckdb
from dotenv import load_dotenv
from gather import DATA_DIR


def safe_error_reason(error):
    """Explain common failures without revealing credentials."""
    message = str(error).lower()

    if "authentication failed" in message:
        return "Database authentication failed. Check username and password."

    if "percent" in message and "url" in message:
        return "Invalid URL encoding. Encode special password characters."

    if "could not translate host name" in message:
        return "Database hostname could not be resolved."

    if "timed out" in message or "timeout" in message:
        return "Connection timed out. Check network and database host."

    if "connection refused" in message:
        return "Connection refused. Check host and port."

    if "permission denied" in message:
        return "Database user does not have the required permissions."

    if "does not exist" in message and "storm_clean" in message:
        return "Local storm_clean table is missing. Run clean.py first."

    if "dependency" in message or "depend on it" in message:
        return "Remote table has dependent objects and cannot be dropped."

    return "Database operation failed. Raw error hidden to protect credentials."


# Tables this script is allowed to copy (names are inserted into SQL, so only
# known names are accepted).
ALLOWED_TABLES = ("storm_clean", "storm_patterns", "storm_itemsets", "storm_outliers",
                  "storm_predictions", "storm_model_metrics")


def main():
    # Usage: python load_supabase.py [table ...]   (default: storm_clean)
    tables = sys.argv[1:] or ["storm_clean"]
    unknown = [t for t in tables if t not in ALLOWED_TABLES]
    if unknown:
        raise SystemExit(f"Unknown table(s): {', '.join(unknown)}. Allowed: {', '.join(ALLOWED_TABLES)}")

    # Read credentials from .env
    load_dotenv()
    db_url = os.environ.get("SUPABASE_DB_URL")
    if not db_url:
        raise SystemExit("SUPABASE_DB_URL is missing from your environment.")

    # Connect to existing DuckDB database
    db_path = Path(DATA_DIR) / "storm.duckdb"
    if not db_path.is_file():
        raise SystemExit(f"Local database not found: {db_path}")

    stage = "opening DuckDB"
    results = []
    try:
        with duckdb.connect(str(db_path)) as con:
            stage = "loading PostgreSQL extension"
            con.execute("INSTALL postgres")
            con.execute("LOAD postgres")

            stage = "connecting to Supabase"
            escaped_url = db_url.replace("'", "''")
            con.execute(f"ATTACH '{escaped_url}' AS supa (TYPE postgres)")

            for table in tables:
                stage = f"counting local rows in {table}"
                local_count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchall()[0][0]
                print(f"Local {table} rows: {local_count:,}")

                # Replace remote table
                stage = f"dropping old Supabase table {table}"
                con.execute(f"DROP TABLE IF EXISTS supa.public.{table}")

                stage = f"uploading {table}"
                con.execute(f"CREATE TABLE supa.public.{table} AS SELECT * FROM {table}")

                stage = f"checking Supabase row count for {table}"
                remote_count = con.execute(f"SELECT COUNT(*) FROM supa.public.{table}").fetchall()[0][0]
                print(f"Supabase public.{table} rows: {remote_count:,}")
                results.append((table, local_count, remote_count))

    except (duckdb.Error, OSError) as error:
        raise SystemExit(f"Failed while {stage}: {safe_error_reason(error)}") from None

    mismatched = [r for r in results if r[1] != r[2]]
    if mismatched:
        raise SystemExit("Row count mismatch: " + "; ".join(
            f"{t} local {l:,} vs Supabase {r:,}" for t, l, r in mismatched))
    print("Row counts match.")


if __name__ == "__main__":
    main()
