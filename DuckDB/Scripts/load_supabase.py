import os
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


def main():
    # Read credentials from .env
    load_dotenv()
    db_url = os.environ.get("SUPABASE_DB_URL")

    if not db_url:
        raise SystemExit(
            "SUPABASE_DB_URL is missing from your environment."
        )

    # Connect to existing DuckDB database
    db_path = Path(DATA_DIR) / "storm.duckdb"

    if not db_path.is_file():
        raise SystemExit(
            f"Local database not found: {db_path}"
        )

    stage = "opening DuckDB"

    try:
        with duckdb.connect(str(db_path)) as con:

            # Count local rows
            stage = "counting local rows"

            local_count = con.execute("""
                SELECT COUNT(*) FROM storm_clean
            """).fetchall()[0][0]

            print(f"Local storm_clean rows: {local_count:,}")

            # PostgreSQL extension
            stage = "loading PostgreSQL extension"

            con.execute("INSTALL postgres")
            con.execute("LOAD postgres")

            # Attach Supabase database
            stage = "connecting to Supabase"

            escaped_url = db_url.replace("'", "''")

            con.execute(
                f"ATTACH '{escaped_url}' AS supa (TYPE postgres)"
            )

            # Replace remote table
            stage = "dropping old Supabase table"

            con.execute("""
                DROP TABLE IF EXISTS supa.public.storm_clean
            """)

            stage = "uploading storm_clean"

            con.execute("""
                CREATE TABLE supa.public.storm_clean AS
                SELECT * FROM storm_clean
            """)

            # Check uploaded rows
            stage = "checking Supabase row count"

            remote_count = con.execute("""
                SELECT COUNT(*)
                FROM supa.public.storm_clean
            """).fetchall()[0][0]

    except (duckdb.Error, OSError) as error:
        raise SystemExit(
            f"Failed while {stage}: {safe_error_reason(error)}"
        ) from None

    print(
        f"Supabase public.storm_clean rows: {remote_count:,}"
    )

    if remote_count != local_count:
        raise SystemExit(
            f"Row count mismatch! "
            f"Local: {local_count:,}, "
            f"Supabase: {remote_count:,}"
        )

    print("Row counts match.")


if __name__ == "__main__":
    main()
