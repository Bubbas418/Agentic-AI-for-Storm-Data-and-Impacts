from pathlib import Path

import duckdb
import numpy as np
from sklearn.ensemble import IsolationForest


DATA_DIR = Path.home() / "storm-data"
DB_PATH = DATA_DIR / "storm.duckdb"


def main():
    if not DB_PATH.is_file():
        raise SystemExit(f"Database not found: {DB_PATH}")

    with duckdb.connect(str(DB_PATH)) as con:
        # Damage must be known. Do not replace missing damage with $0.
        storms = con.execute("""
            SELECT event_id, event_type, year, damage_total_usd,
                   COALESCE(deaths_direct, 0) + COALESCE(deaths_indirect, 0)
                       AS deaths,
                   COALESCE(injuries_direct, 0) + COALESCE(injuries_indirect, 0)
                       AS injuries,
                   date_diff('second', begin_timestamp, end_timestamp) / 3600.0
                       AS duration_hours
            FROM storm_clean
            WHERE damage_total_usd IS NOT NULL
        """).df()

        known_count = len(storms)
        # Invalid/missing duration and negative values are excluded rather than fabricated.
        valid = (
            storms["damage_total_usd"].ge(0)
            & storms["deaths"].ge(0)
            & storms["injuries"].ge(0)
            & storms["duration_hours"].notna()
            & storms["duration_hours"].ge(0)
        )
        storms = storms.loc[valid].copy()
        if storms.empty:
            raise SystemExit("No usable records; check damage and timestamp columns.")

        storms["log_damage"] = np.log1p(storms["damage_total_usd"])
        storms["log_duration"] = np.log1p(storms["duration_hours"])
        features = ["log_damage", "deaths", "injuries", "log_duration"]
        if not np.isfinite(storms[features].to_numpy(dtype=float)).all():
            raise SystemExit("Feature matrix has non-finite values; inspect storm_clean.")

        model = IsolationForest(
            n_estimators=200,
            contamination=0.01,
            random_state=42,
            n_jobs=-1,
        )
        x = storms[features]
        storms["is_outlier"] = model.fit_predict(x) == -1
        storms["anomaly_score"] = -model.score_samples(x)
        storms = storms.sort_values(
            ["anomaly_score", "event_id"], ascending=[False, True], kind="stable"
        ).reset_index(drop=True)
        storms["anomaly_rank"] = np.arange(1, len(storms) + 1)

        # Explicit output schema; retain the actual impact values for explanations.
        result = storms[[
            "event_id", "event_type", "year", "anomaly_score",
            "anomaly_rank", "is_outlier", "log_damage", "damage_total_usd",
            "deaths", "injuries", "duration_hours", "log_duration",
        ]]
        con.register("outlier_results", result)
        con.execute("""
            CREATE OR REPLACE TABLE storm_outliers AS
            SELECT CAST(event_id AS BIGINT) AS event_id,
                   CAST(event_type AS VARCHAR) AS event_type,
                   CAST(year AS INTEGER) AS year,
                   CAST(anomaly_score AS DOUBLE) AS anomaly_score,
                   CAST(anomaly_rank AS BIGINT) AS anomaly_rank,
                   CAST(is_outlier AS BOOLEAN) AS is_outlier,
                   CAST(log_damage AS DOUBLE) AS log_damage,
                   CAST(damage_total_usd AS DOUBLE) AS damage_total_usd,
                   CAST(deaths AS INTEGER) AS deaths,
                   CAST(injuries AS INTEGER) AS injuries,
                   CAST(duration_hours AS DOUBLE) AS duration_hours,
                   CAST(log_duration AS DOUBLE) AS log_duration
            FROM outlier_results
        """)
        con.unregister("outlier_results")

        total, flagged = con.execute("""
            SELECT COUNT(*), COUNT(*) FILTER (WHERE is_outlier)
            FROM storm_outliers
        """).fetchall()[0]
        print(f"Known-damage events: {known_count:,}")
        print(f"Excluded due to invalid/missing features: {known_count - total:,}")
        print(f"Scored events: {total:,}; flagged outliers: {flagged:,} ({flagged / total:.2%})")

        # Select the costliest recent events FROM THE SOURCE, not just flagged rows.
        # LEFT JOIN makes it clear if some costly events were excluded from scoring.
        recent = con.execute("""
            WITH top_damage AS (
                SELECT event_id, event_type, year, damage_total_usd
                FROM storm_clean
                WHERE year IN (2023, 2024)
                  AND damage_total_usd IS NOT NULL
                ORDER BY damage_total_usd DESC, event_id ASC
                LIMIT 50
            )
            SELECT COUNT(*) AS recent_top_n,
                   COUNT(o.event_id) AS scored_top_n,
                   COUNT(*) FILTER (WHERE o.is_outlier) AS flagged_top_n
            FROM top_damage t
            LEFT JOIN storm_outliers o USING (event_id)
        """).fetchall()[0]
        top_n, scored_top_n, flagged_top_n = recent
        print(f"2023-24 costliest events: {top_n}; scored: {scored_top_n}")
        print(f"{flagged_top_n} of the {top_n} costliest recent storms were flagged.")
        if top_n != 50 or scored_top_n != top_n:
            print("Note: fewer than 50 candidates or some were excluded from scoring.")

        print("\nTop 10 flagged storms (highest anomaly score first):")
        print("rank  event_id    year  event_type                    score    damage_usd  deaths  injuries  hours")
        for rank, event_id, year, event_type, score, damage, deaths, injuries, hours in con.execute("""
            SELECT anomaly_rank, event_id, year, event_type, anomaly_score,
                   damage_total_usd, deaths, injuries, duration_hours
            FROM storm_outliers
            WHERE is_outlier
            ORDER BY anomaly_rank
            LIMIT 10
        """).fetchall():
            print(f"{rank:>4}  {event_id:<10}  {year}  {event_type[:29]:<29} "
                  f"{score:>7.4f}  {damage:>12,.0f}  {deaths:>6}  {injuries:>8}  {hours:>7.1f}")
        print("\nSaved local DuckDB table: storm_outliers")
        print("Upload with: python DuckDB/Scripts/load_supabase.py storm_outliers")


if __name__ == "__main__":
    main()