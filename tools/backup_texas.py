
"""Back up the Texas storm data before working on all states."""

import json
import shutil
from datetime import datetime
from pathlib import Path

import duckdb


# Folder where the DuckDB database is stored
DATA_DIR = Path(r"C:\Users\mike\storm-data")

DB_PATH = DATA_DIR / "storm.duckdb"
BACKUP_DIR = DATA_DIR / "texas_midterm_backup"

# Tables and row counts from our midterm report
TABLES = {
    "storm_clean": 125419,
    "storm_itemsets": 29,
    "storm_patterns": 25,
    "storm_outliers": 91357,
    "storm_predictions": 11944,
    "storm_model_metrics": 3,
}

MODEL_FILES = [
    "severity_lgbm.txt",
    "severity_categories.json",
]


def main():

    # Make sure the database exists
    if not DB_PATH.exists():
        print("Database not found:", DB_PATH)
        return

    # Don't overwrite an old backup
    if BACKUP_DIR.exists():
        print("Backup folder already exists.")
        print("Check it before running this again.")
        return

    print("Checking Texas tables...")

    # Check the tables before making a backup
    with duckdb.connect(str(DB_PATH), read_only=True) as con:

        existing = {
            row[0] for row in con.execute("SHOW TABLES").fetchall()
        }

        for table, expected in TABLES.items():

            if table not in existing:
                print("Missing table:", table)
                return

            count = con.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchall()[0][0]

            print(f"{table}: {count:,}")

            if count != expected:
                print("Count does not match the midterm report.")
                print("Expected:", expected)
                return

        # Make sure storm_clean is still Texas-only
        states = con.execute("""
            SELECT COUNT(DISTINCT UPPER(TRIM(state)))
            FROM storm_clean
        """).fetchall()[0][0]

        texas_count = con.execute("""
            SELECT COUNT(*)
            FROM storm_clean
            WHERE UPPER(TRIM(state)) = 'TEXAS'
        """).fetchall()[0][0]

        if states != 1 or texas_count != TABLES["storm_clean"]:
            print("storm_clean is not Texas-only.")
            print("Stopping so we don't back up the wrong data.")
            return

    # Copy the DuckDB database
    print("\nBacking up database...")

    BACKUP_DIR.mkdir()

    backup_db = BACKUP_DIR / "storm_texas_midterm.duckdb"
    shutil.copy2(DB_PATH, backup_db)

    # Copy model files
    for filename in MODEL_FILES:

        source = DATA_DIR / filename

        if source.exists():
            shutil.copy2(source, BACKUP_DIR / filename)
            print("Saved:", filename)
        else:
            print("Warning: could not find", filename)

    # Verify the copied database
    with duckdb.connect(str(backup_db), read_only=True) as con:

        for table, expected in TABLES.items():

            count = con.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchall()[0][0]

            if count != expected:
                print("Backup verification failed:", table)
                return

    # Create Texas copies in the original database
    print("\nCreating Texas snapshot tables...")

    with duckdb.connect(str(DB_PATH)) as con:

        existing = {
            row[0] for row in con.execute("SHOW TABLES").fetchall()
        }

        for table in TABLES:
            if table + "_tx" in existing:
                print("Snapshot already exists:", table + "_tx")
                print("Stopping without replacing snapshots.")
                return

        con.execute("BEGIN TRANSACTION")

        try:

            for table in TABLES:
                con.execute(
                    f"CREATE TABLE {table}_tx AS SELECT * FROM {table}"
                )

            for table, expected in TABLES.items():

                count = con.execute(
                    f"SELECT COUNT(*) FROM {table}_tx"
                ).fetchall()[0][0]

                if count != expected:
                    raise ValueError(
                        f"Wrong snapshot count for {table}_tx"
                    )

            con.execute("COMMIT")

        except Exception:
            con.execute("ROLLBACK")
            raise

    # Save a small record of what we backed up
    info = {
        "date": datetime.now().isoformat(),
        "database": str(DB_PATH),
        "backup": str(backup_db),
        "tables": TABLES,
    }

    with open(BACKUP_DIR / "backup_manifest.json", "w") as file:
        json.dump(info, file, indent=4)

    print("\nSUCCESS!")
    print("Texas database and tables backed up.")
    print("Backup saved to:", BACKUP_DIR)


if __name__ == "__main__":
    main()
