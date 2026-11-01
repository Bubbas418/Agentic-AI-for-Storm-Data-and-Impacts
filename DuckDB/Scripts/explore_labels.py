import duckdb
from gather import DATA_DIR


def main():
    db_path = DATA_DIR / "storm.duckdb"
    if not db_path.is_file():
        raise SystemExit(f"Database not found: {db_path}. Run clean.py first.")

    with duckdb.connect(str(db_path), read_only=True) as con:
        print("Damage and casualty coverage:")
        row = con.execute("""
            SELECT COUNT(*) AS total_events,
                   COUNT(*) FILTER (WHERE damage_total_usd IS NULL) AS unknown_damage,
                   COUNT(*) FILTER (WHERE damage_total_usd = 0) AS zero_damage,
                   COUNT(*) FILTER (WHERE damage_total_usd > 0) AS positive_damage,
                   COUNT(*) FILTER (WHERE COALESCE(deaths_direct, 0) + COALESCE(deaths_indirect, 0) > 0) AS death_events,
                   COUNT(*) FILTER (WHERE COALESCE(injuries_direct, 0) + COALESCE(injuries_indirect, 0) > 0) AS injury_events,
                   SUM(COALESCE(deaths_direct, 0) + COALESCE(deaths_indirect, 0)) AS total_deaths,
                   SUM(COALESCE(injuries_direct, 0) + COALESCE(injuries_indirect, 0)) AS total_injuries,
                   COUNT(*) FILTER (WHERE damage_total_usd IS NULL
                       AND COALESCE(deaths_direct, 0) + COALESCE(deaths_indirect, 0) = 0
                       AND COALESCE(injuries_direct, 0) + COALESCE(injuries_indirect, 0) = 0) AS unlabeled_candidates
            FROM storm_clean
        """).fetchall()[0]
        for label, value in zip(("Events", "Unknown damage", "Zero damage", "Positive damage", "Events with deaths", "Events with injuries", "Total deaths", "Total injuries", "Unknown damage, no casualties"), row):
            print(f"  {label}: {value:,}" if value is not None else f"  {label}: NULL")

        print("\nPositive damage percentiles (USD; zero and NULL excluded):")
        values = con.execute("""
            SELECT QUANTILE_CONT(damage_total_usd, 0.25),
                   QUANTILE_CONT(damage_total_usd, 0.50),
                   QUANTILE_CONT(damage_total_usd, 0.75),
                   QUANTILE_CONT(damage_total_usd, 0.90),
                   QUANTILE_CONT(damage_total_usd, 0.95),
                   QUANTILE_CONT(damage_total_usd, 0.99),
                   MAX(damage_total_usd)
            FROM storm_clean
            WHERE damage_total_usd > 0
        """).fetchall()[0]
        for percentile, value in zip(("P25", "P50", "P75", "P90", "P95", "P99", "Max"), values):
            print(f"  {percentile}: ${value:,.0f}" if value is not None else f"  {percentile}: n/a")

        print("\nDamage coverage and casualties by event type:")
        for event_type, count, positive, deaths, injuries in con.execute("""
            SELECT event_type, COUNT(*) AS events,
                   COUNT(*) FILTER (WHERE damage_total_usd > 0) AS with_damage,
                   SUM(COALESCE(deaths_direct, 0) + COALESCE(deaths_indirect, 0)) AS deaths,
                   SUM(COALESCE(injuries_direct, 0) + COALESCE(injuries_indirect, 0)) AS injuries
            FROM storm_clean
            GROUP BY event_type
            ORDER BY events DESC, event_type
        """).fetchall():
            print(f"  {event_type}: events={count:,}, damage>0={positive:,}, deaths={deaths or 0:,}, injuries={injuries or 0:,}")


if __name__ == "__main__":
    main()