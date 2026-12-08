"""
label_severity.py: add severity labels to storm_clean.

Run this after clean.py. It works on the national dataset
and keeps the same severity rules we used for Texas.

Primary labels:
    A = $50,000
    B = $1,000,000

Sensitivity labels:
    A = $12,000
    B = $300,000

Rules:
    severe = any deaths or damage >= B
    significant = any injuries or damage >= A
    minor = damage > 0
    none = damage == 0
    NULL = unknown damage and no casualties

Year splits:
    train: 1996-2019
    validation: 2020-2022
    test: 2023-2024
"""

import duckdb
from gather import DATA_DIR


PRIMARY = (50_000, 1_000_000)
SENSITIVITY = (12_000, 300_000)

LEVELS = ["none", "minor", "significant", "severe", None]
SPLITS = ["train", "validation", "test"]

EXPECTED_NATIONAL_ROWS = 1_708_370
EXPECTED_TEXAS_ROWS = 125_419


def severity_sql(a, b):
    """Make the SQL CASE statement for severity."""

    deaths = """
        (COALESCE(deaths_direct, 0) +
         COALESCE(deaths_indirect, 0))
    """

    injuries = """
        (COALESCE(injuries_direct, 0) +
         COALESCE(injuries_indirect, 0))
    """

    return f"""
        CASE
            WHEN {deaths} > 0
              OR damage_total_usd >= {b}
                THEN 'severe'

            WHEN {injuries} > 0
              OR damage_total_usd >= {a}
                THEN 'significant'

            WHEN damage_total_usd > 0
                THEN 'minor'

            WHEN damage_total_usd = 0
                THEN 'none'

            ELSE NULL
        END
    """


SPLIT_SQL = """
    CASE
        WHEN year <= 2019 THEN 'train'
        WHEN year <= 2022 THEN 'validation'
        ELSE 'test'
    END
"""


def print_distribution(con, column):
    """Print severity counts for train, validation and test."""

    rows = con.execute(f"""
        SELECT
            {SPLIT_SQL} AS split,
            {column} AS level,
            COUNT(*) AS n
        FROM storm_clean
        GROUP BY 1, 2
    """).fetchall()

    counts = {(s, l): n for s, l, n in rows}

    print(f"\n{column}:")
    print("Count and percentage of labeled rows")
    print(f"  {'level':<12}" +
          "".join(f"{s:>22}" for s in SPLITS))

    for level in LEVELS:

        cells = []

        for split in SPLITS:

            labeled = sum(
                counts.get((split, l), 0)
                for l in LEVELS
                if l is not None
            )

            n = counts.get((split, level), 0)

            if level is not None and labeled > 0:
                pct = f"({n / labeled:.1%})"
            else:
                pct = "(unlabeled)"

            cells.append(f"{n:>10,} {pct:>11}")

        print(f"  {str(level):<12}" + "".join(cells))

    totals = [
        sum(counts.get((split, level), 0)
            for level in LEVELS)
        for split in SPLITS
    ]

    print(
        f"  {'total':<12}" +
        "".join(f"{total:>10,} {'':>11}" for total in totals)
    )


def verify(con, column, b):
    """Check that the severity labels make sense."""

    total, labeled_sum, bad_deaths, bad_big, bad_null = con.execute(f"""
        SELECT
            COUNT(*),

            COUNT(*) FILTER (
                WHERE {column} IN
                ('none', 'minor', 'significant', 'severe')
                OR {column} IS NULL
            ),

            COUNT(*) FILTER (
                WHERE COALESCE(deaths_direct, 0) +
                      COALESCE(deaths_indirect, 0) > 0
                  AND {column} IS DISTINCT FROM 'severe'
            ),

            COUNT(*) FILTER (
                WHERE damage_total_usd >= {b}
                  AND {column} IS DISTINCT FROM 'severe'
            ),

            COUNT(*) FILTER (
                WHERE {column} IS NULL
                  AND (
                      damage_total_usd IS NOT NULL
                      OR COALESCE(deaths_direct, 0) > 0
                      OR COALESCE(deaths_indirect, 0) > 0
                      OR COALESCE(injuries_direct, 0) > 0
                      OR COALESCE(injuries_indirect, 0) > 0
                  )
            )

        FROM storm_clean
    """).fetchall()[0]

    checks = {
        "Every row has a valid label or NULL":
            total == labeled_sum,

        "Events with deaths are severe":
            bad_deaths == 0,

        "Events with damage >= B are severe":
            bad_big == 0,

        "NULL only for unknown damage and no casualties":
            bad_null == 0,
    }

    for name, ok in checks.items():

        if ok:
            print("[PASS]", name)
        else:
            print("[FAIL]", name)

    if not all(checks.values()):
        raise SystemExit(
            f"Verification failed for {column}"
        )


def main():

    db_path = DATA_DIR / "storm.duckdb"

    if not db_path.is_file():
        raise SystemExit(
            f"Database not found: {db_path}"
        )

    with duckdb.connect(str(db_path)) as con:

        # Make sure we are using the national dataset
        national_count = con.execute("""
            SELECT COUNT(*) FROM storm_clean
        """).fetchall()[0][0]

        if national_count != EXPECTED_NATIONAL_ROWS:
            raise SystemExit(
                f"Expected {EXPECTED_NATIONAL_ROWS:,} national rows, "
                f"found {national_count:,}"
            )

        # Check that our original Texas data is still saved
        texas_count = con.execute("""
            SELECT COUNT(*) FROM storm_clean_tx
        """).fetchall()[0][0]

        if texas_count != EXPECTED_TEXAS_ROWS:
            raise SystemExit(
                "Texas backup row count does not match."
            )

        print("National data verified:", national_count)
        print("Texas backup verified:", texas_count)

        # Remove old severity columns if they already exist
        existing = {
            row[0]
            for row in con.execute(
                "DESCRIBE storm_clean"
            ).fetchall()
        }

        old_columns = [
            column
            for column in ["severity", "severity_sensitivity"]
            if column in existing
        ]

        exclude = ""

        if old_columns:
            exclude = " EXCLUDE (" + ", ".join(old_columns) + ")"

        # Rebuild the table with both severity columns
        con.execute(f"""
            CREATE OR REPLACE TABLE storm_clean AS
            SELECT
                *{exclude},
                {severity_sql(*PRIMARY)} AS severity,
                {severity_sql(*SENSITIVITY)} AS severity_sensitivity
            FROM storm_clean
        """)

        # Print counts after labeling
        total = con.execute("""
            SELECT COUNT(*) FROM storm_clean
        """).fetchall()[0][0]

        print(f"\nstorm_clean rows: {total:,}")

        # Print and check both severity rules
        for column, (a, b) in [
            ("severity", PRIMARY),
            ("severity_sensitivity", SENSITIVITY)
        ]:

            print(
                f"\nChecking {column} "
                f"(A=${a:,}, B=${b:,})"
            )

            print_distribution(con, column)
            verify(con, column, b)

    print("\nNational severity labeling finished!")


if __name__ == "__main__":
    main()
