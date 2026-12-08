
"""Recover missing Texas result tables from Supabase."""

import os
from pathlib import Path

import duckdb
from dotenv import load_dotenv


DATA_DIR = Path(r"C:\Users\mike\storm-data")
DB_PATH = DATA_DIR / "storm.duckdb"

# The three tables missing from local DuckDB
TABLES = {
    "storm_outliers": 91357,
    "storm_predictions": 11944,
    "storm_model_metrics": 3
}


def main():
    # .env is in the repository root
    repo_folder = Path(__file__).resolve().parent.parent
    load_dotenv(repo_folder / ".env")

    db_url = os.environ.get("SUPABASE_DB_URL")

    if not db_url:
        print("SUPABASE_DB_URL was not found in .env")
        return

    if not DB_PATH.exists():
        print("Local DuckDB database was not found.")
        return

    with duckdb.connect(str(DB_PATH)) as con:

        # Check that our Texas snapshots exist
        existing = {
            row[0] for row in con.execute(
                "SHOW TABLES"
            ).fetchall()
        }

        for table in ["storm_clean_tx",
                      "storm_itemsets_tx",
                      "storm_patterns_tx"]:

            if table not in existing:
                print("Missing Texas snapshot:", table)
                return

        # Don't overwrite previously recovered tables
        for table in TABLES:
            if table + "_tx" in existing:
                print("Already exists:", table + "_tx")
                print("Stopping to avoid overwriting it.")
                return

        print("Loading PostgreSQL extension...")
        con.execute("INSTALL postgres")
        con.execute("LOAD postgres")

        try:
            # Escape quotes before using URL in SQL
            safe_url = db_url.replace("'", "''")

            # Read-only Supabase connection
            con.execute(
                f"ATTACH '{safe_url}' AS supa "
                "(TYPE postgres, READ_ONLY)"
            )

            print("Checking Supabase tables...")

            # Verify remote counts before copying
            for table, expected in TABLES.items():

                count = con.execute(
                    f"SELECT COUNT(*) "
                    f"FROM supa.public.{table}"
                ).fetchall()[0][0]

                print(table, count)

                if count != expected:
                    print("Unexpected row count. Stopping.")
                    return

            # Create local copies
            print("\nRecovering Texas results...")

            con.execute("BEGIN TRANSACTION")

            try:
                for table, expected in TABLES.items():

                    new_name = table + "_tx"

                    con.execute(
                        f"CREATE TABLE {new_name} AS "
                        f"SELECT * FROM supa.public.{table}"
                    )

                    count = con.execute(
                        f"SELECT COUNT(*) FROM {new_name}"
                    ).fetchall()[0][0]

                    if count != expected:
                        raise ValueError(
                            "Wrong row count for " + new_name
                        )

                    print(new_name, count)

                con.execute("COMMIT")

            except Exception:
                con.execute("ROLLBACK")
                raise

        except duckdb.Error:
            # Don't print raw connection errors.
            # They can contain the database password.
            print("Supabase connection or recovery failed.")
            print("Check the URL, network, and table names.")
            return

    print("\nSUCCESS!")
    print("All six Texas snapshot tables are available.")


if __name__ == "__main__":
    main()
