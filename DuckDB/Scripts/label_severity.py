"""
label_severity.py: add severity labels to storm_clean (pipeline step after clean.py).

Run order: gather.py -> clean.py -> label_severity.py -> load_supabase.py
(clean.py rebuilds storm_clean without labels, so rerun this after any re-clean.)

Adds two columns, both built from information known only AFTER a storm
(labels, never model inputs):

  severity              primary rule:     A = $50,000,  B = $1,000,000
  severity_sensitivity  sensitivity rule: A = $12,000,  B = $300,000

Rule (checked top to bottom, first match wins):
  severe       any death (direct or indirect)   OR  total damage >= B
  significant  any injury (direct or indirect)  OR  total damage >= A
  minor        total damage > 0
  none         total damage = 0 (reported as zero)
  NULL         damage unknown (NULL) and no deaths or injuries -> unlabeled,
               excluded from training and evaluation

Damage = damage_total_usd (property + crops). Cutoffs come from the Texas
distribution of positive damage: P75 = $50,000, P95 = about $1.5M (rounded to
the $1M "million-dollar storm" line); the sensitivity rule uses P50 and P90.

Splits (by year): train 1996-2019, validation 2020-2022, test 2023-2024.
"""
import duckdb
from gather import DATA_DIR

PRIMARY = (50_000, 1_000_000)
SENSITIVITY = (12_000, 300_000)
LEVELS = ["none", "minor", "significant", "severe", None]
SPLITS = ["train", "validation", "test"]


def severity_sql(a, b):
    """CASE expression for one (A, B) cutoff pair. Casualties override damage."""
    deaths = "(COALESCE(deaths_direct, 0) + COALESCE(deaths_indirect, 0))"
    injuries = "(COALESCE(injuries_direct, 0) + COALESCE(injuries_indirect, 0))"
    return f"""CASE
        WHEN {deaths} > 0 OR damage_total_usd >= {b} THEN 'severe'
        WHEN {injuries} > 0 OR damage_total_usd >= {a} THEN 'significant'
        WHEN damage_total_usd > 0 THEN 'minor'
        WHEN damage_total_usd = 0 THEN 'none'
        ELSE NULL
    END"""


SPLIT_SQL = """CASE WHEN year <= 2019 THEN 'train'
                    WHEN year <= 2022 THEN 'validation'
                    ELSE 'test' END"""


def print_distribution(con, column):
    rows = con.execute(f"""
        SELECT {SPLIT_SQL} AS split, {column} AS level, COUNT(*) AS n
        FROM storm_clean GROUP BY 1, 2
    """).fetchall()
    counts = {(s, l): n for s, l, n in rows}
    print(f"\n{column}: count (% of labeled rows in that split)")
    print(f"  {'level':<12}" + "".join(f"{s:>22}" for s in SPLITS))
    for level in LEVELS:
        cells = []
        for s in SPLITS:
            labeled = sum(counts.get((s, l), 0) for l in LEVELS if l)
            n = counts.get((s, level), 0)
            pct = f"({n / labeled:.1%})" if level and labeled else "(unlabeled)"
            cells.append(f"{n:>10,} {pct:>11}")
        print(f"  {str(level):<12}" + "".join(cells))
    totals = [sum(counts.get((s, l), 0) for l in LEVELS) for s in SPLITS]
    print(f"  {'total':<12}" + "".join(f"{t:>10,} {'':>11}" for t in totals))


def verify(con, column, b):
    """Sanity checks: every row accounted for, overrides applied correctly."""
    total, labeled_sum, bad_deaths, bad_big, bad_null = con.execute(f"""
        SELECT COUNT(*),
               COUNT(*) FILTER (WHERE {column} IN ('none','minor','significant','severe') OR {column} IS NULL),
               COUNT(*) FILTER (WHERE COALESCE(deaths_direct,0) + COALESCE(deaths_indirect,0) > 0
                                  AND {column} <> 'severe'),
               COUNT(*) FILTER (WHERE damage_total_usd >= {b} AND {column} <> 'severe'),
               COUNT(*) FILTER (WHERE {column} IS NULL AND damage_total_usd IS NOT NULL)
        FROM storm_clean
    """).fetchall()[0]
    checks = {
        "every row has a level or NULL": total == labeled_sum,
        "all events with deaths are severe": bad_deaths == 0,
        "all events >= B are severe": bad_big == 0,
        "NULL only when damage is unknown": bad_null == 0,
    }
    for name, ok in checks.items():
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    if not all(checks.values()):
        raise SystemExit(f"Verification failed for {column}.")


def main():
    db_path = DATA_DIR / "storm.duckdb"
    if not db_path.is_file():
        raise SystemExit(f"Database not found: {db_path}. Run gather.py and clean.py first.")

    with duckdb.connect(str(db_path)) as con:
        existing = {r[0] for r in con.execute("DESCRIBE storm_clean").fetchall()}
        drop = [c for c in ("severity", "severity_sensitivity") if c in existing]
        exclude = f" EXCLUDE ({', '.join(drop)})" if drop else ""

        con.execute(f"""
            CREATE OR REPLACE TABLE storm_clean AS
            SELECT *{exclude},
                   {severity_sql(*PRIMARY)} AS severity,
                   {severity_sql(*SENSITIVITY)} AS severity_sensitivity
            FROM storm_clean
        """)

        n = con.execute("SELECT COUNT(*) FROM storm_clean").fetchall()[0][0]
        print(f"storm_clean rows: {n:,}")
        for column, (a, b) in (("severity", PRIMARY), ("severity_sensitivity", SENSITIVITY)):
            print_distribution(con, column)
            print(f"Checks for {column} (A=${a:,}, B=${b:,}):")
            verify(con, column, b)


if __name__ == "__main__":
    main()