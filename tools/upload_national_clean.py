
"""
Upload national storm_clean to Supabase in smaller batches.

Run from the repository root:

    python -u tools/upload_national_clean.py

If the upload gets interrupted, run the same command again.
The script resumes using the last saved event_id.

This does NOT replace the original Texas storm_clean table.
"""

import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv


DATA_DIR = Path.home() / "storm-data"
DB_PATH = DATA_DIR / "storm.duckdb"

LOCAL_TABLE = "storm_clean"
REMOTE_TABLE = "storm_clean_national"

EXPECTED_ROWS = 1_708_370
BATCH_SIZE = 10_000


def safe_error(error):
    """Give useful error information without printing credentials."""

    message = str(error).lower()

    if "timeout" in message or "timed out" in message:
        return "Database request timed out."
    if "disk" in message or "space" in message or "quota" in message:
        return "Possible database storage or resource limit."
    if "permission denied" in message:
        return "Database permission denied."
    if "connection" in message or "network" in message:
        return "Database connection failed."
    if "duplicate" in message or "constraint" in message:
        return "Database constraint or duplicate record error."
    if "memory" in message:
        return "Database memory limit reached."
    if "conversion" in message or "cast" in message:
        return "Data type conversion error."

    return "Database operation failed. Check the Supabase database logs."


def remote_exists(con):
    count = con.execute("""
        SELECT COUNT(*)
        FROM duckdb_tables()
        WHERE database_name = 'supa'
          AND schema_name = 'public'
          AND table_name = ?
    """, [REMOTE_TABLE]).fetchall()[0][0]

    return count > 0


def main():
    repo_dir = Path(__file__).resolve().parent.parent
    load_dotenv(repo_dir / ".env")

    db_url = os.environ.get("SUPABASE_DB_URL")

    if not db_url:
        raise SystemExit("SUPABASE_DB_URL missing from .env.")

    if not DB_PATH.is_file():
        raise SystemExit("Local DuckDB database not found.")

    stage = "opening database"

    try:
        with duckdb.connect(str(DB_PATH)) as con:

            # Check local dataset
            stage = "checking local records"

            total, unique_ids, null_ids = con.execute("""
                SELECT
                    COUNT(*),
                    COUNT(DISTINCT event_id),
                    COUNT(*) FILTER (WHERE event_id IS NULL)
                FROM storm_clean
            """).fetchall()[0]

            print(f"Local records: {total:,}")
            print(f"Unique event IDs: {unique_ids:,}")

            if total != EXPECTED_ROWS:
                raise ValueError("National row count is incorrect.")

            if unique_ids != total or null_ids != 0:
                raise ValueError(
                    "Event IDs must be unique and non-NULL "
                    "for this resume method."
                )

            # Load PostgreSQL connection
            stage = "connecting to Supabase"

            con.execute("INSTALL postgres")
            con.execute("LOAD postgres")

            escaped_url = db_url.replace("'", "''")

            con.execute(
                f"ATTACH '{escaped_url}' AS supa (TYPE postgres)"
            )

            print("Connected to Supabase.")

            # Create the empty remote table only if missing
            stage = "creating national table"

            if not remote_exists(con):
                print("Creating empty national table...")

                con.execute(f"""
                    CREATE TABLE supa.public.{REMOTE_TABLE} AS
                    SELECT *
                    FROM {LOCAL_TABLE}
                    WHERE FALSE
                """)

            else:
                print("National table already exists. Checking resume point.")

            # Check column names before inserting
            local_columns = [
                row[0] for row in
                con.execute(
                    f"DESCRIBE {LOCAL_TABLE}"
                ).fetchall()
            ]

            remote_columns = [
                row[0] for row in
                con.execute(
                    f"DESCRIBE supa.public.{REMOTE_TABLE}"
                ).fetchall()
            ]

            if local_columns != remote_columns:
                raise ValueError(
                    "Local and remote columns do not match. "
                    "Stopping to prevent incorrect uploads."
                )

            # Find where a previous upload stopped
            stage = "checking existing upload"

            remote_count, last_id = con.execute(f"""
                SELECT COUNT(*), MAX(event_id)
                FROM supa.public.{REMOTE_TABLE}
            """).fetchall()[0]

            print(f"Already uploaded: {remote_count:,}")

            # Check that existing remote rows form the expected prefix.
            if last_id is not None:
                expected_prefix = con.execute(f"""
                    SELECT COUNT(*)
                    FROM {LOCAL_TABLE}
                    WHERE event_id <= ?
                """, [last_id]).fetchall()[0][0]

                if remote_count != expected_prefix:
                    raise ValueError(
                        "Remote records do not match a complete "
                        "event ID prefix. Resume is unsafe."
                    )

            if remote_count > total:
                raise ValueError("Remote row count exceeds local records.")

            # Insert batches based on event ID
            while remote_count < total:

                stage = "preparing next batch"

                next_count, next_last_id = con.execute(f"""
                    SELECT COUNT(*), MAX(event_id)
                    FROM (
                        SELECT event_id
                        FROM {LOCAL_TABLE}
                        WHERE event_id > ?
                        ORDER BY event_id
                        LIMIT ?
                    )
                """, [
                    last_id if last_id is not None else -1,
                    BATCH_SIZE
                ]).fetchall()[0]

                if next_count == 0:
                    raise ValueError(
                        "No remaining records, but counts do not match."
                    )

                stage = "uploading batch"

                con.execute(f"""
                    INSERT INTO supa.public.{REMOTE_TABLE}
                    SELECT *
                    FROM {LOCAL_TABLE}
                    WHERE event_id > ?
                      AND event_id <= ?
                """, [
                    last_id if last_id is not None else -1,
                    next_last_id
                ])

                # Confirm the new batch was committed.
                stage = "checking saved batch"

                new_count = con.execute(f"""
                    SELECT COUNT(*)
                    FROM supa.public.{REMOTE_TABLE}
                """).fetchall()[0][0]

                if new_count != remote_count + next_count:
                    raise ValueError(
                        "Uploaded count mismatch. "
                        "Check the remote table before retrying."
                    )

                remote_count = new_count
                last_id = next_last_id

                print(
                    f"Uploaded {remote_count:,}/{total:,} "
                    f"({remote_count / total:.1%})",
                    flush=True
                )

            # Final verification
            stage = "final verification"

            final_count = con.execute(f"""
                SELECT COUNT(*)
                FROM supa.public.{REMOTE_TABLE}
            """).fetchall()[0][0]

            if final_count != total:
                raise ValueError("Final row counts do not match.")

            print("\nSUCCESS!")
            print(f"Local records: {total:,}")
            print(f"Supabase records: {final_count:,}")
            print("National storm data upload complete.")

    except duckdb.Error as error:
        raise SystemExit(
            f"Failed while {stage}: {safe_error(error)}"
        ) from None

    except ValueError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
