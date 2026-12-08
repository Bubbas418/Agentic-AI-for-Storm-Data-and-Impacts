
"""Save the Texas tables before switching to national data."""

from pathlib import Path
import duckdb

DATA_DIR = Path(r"C:\Users\mike\storm-data")
DB_PATH = DATA_DIR / "storm.duckdb"

tables = {
    "storm_clean": 125419,
    "storm_itemsets": 29,
    "storm_patterns": 25
}


def main():
    with duckdb.connect(str(DB_PATH)) as con:

        # Make sure we don't overwrite anything
        existing = [
            row[0] for row in
            con.execute("SHOW TABLES").fetchall()
        ]

        for table in tables:
            if table + "_tx" in existing:
                print(table + "_tx already exists. Stopping.")
                return

        # Check original counts first
        for table, expected in tables.items():
            count = con.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchall()[0][0]

            if count != expected:
                print("Wrong count for", table)
                return

        # Create all copies together
        con.execute("BEGIN TRANSACTION")

        try:
            for table in tables:
                con.execute(
                    f"CREATE TABLE {table}_tx AS "
                    f"SELECT * FROM {table}"
                )

            # Check the new copies
            for table, expected in tables.items():
                count = con.execute(
                    f"SELECT COUNT(*) FROM {table}_tx"
                ).fetchall()[0][0]

                if count != expected:
                    raise ValueError(
                        "Count did not match for " + table
                    )

                print(table + "_tx:", count)

            con.execute("COMMIT")
            print("Texas local snapshots saved!")

        except Exception:
            con.execute("ROLLBACK")
            raise


if __name__ == "__main__":
    main()
