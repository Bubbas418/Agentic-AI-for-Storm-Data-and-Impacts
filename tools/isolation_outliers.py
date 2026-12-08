"""
isolation_outliers.py

Find unusual storms using Isolation Forest.

This version works with the national storm dataset.

It trains:
1. One model using all storm types.
2. Separate models for each event type.

Features:
    log damage
    deaths
    injuries
    log duration

Unknown damage is not replaced with zero.

Results are saved in storm_outliers.
The original Texas results stay in storm_outliers_tx.
"""

from pathlib import Path

import duckdb
import numpy as np
from sklearn.ensemble import IsolationForest


DATA_DIR = Path.home() / "storm-data"
DB_PATH = DATA_DIR / "storm.duckdb"

EXPECTED_ROWS = 1_708_370
EXPECTED_TEXAS_OUTLIERS = 91_357

CONTAMINATION = 0.01
N_TREES = 200
MIN_TYPE_ROWS = 100

FEATURES = [
    "log_damage",
    "deaths",
    "injuries",
    "log_duration"
]


def make_model():
    """Create an Isolation Forest with the same settings."""

    return IsolationForest(
        n_estimators=N_TREES,
        contamination=CONTAMINATION,
        random_state=42,
        n_jobs=-1
    )


def main():

    if not DB_PATH.is_file():
        raise SystemExit("Database not found: " + str(DB_PATH))

    with duckdb.connect(str(DB_PATH)) as con:

        # Check that national cleaning was completed
        national_count = con.execute("""
            SELECT COUNT(*) FROM storm_clean
        """).fetchall()[0][0]

        if national_count != EXPECTED_ROWS:
            raise SystemExit(
                f"Expected {EXPECTED_ROWS:,} national rows, "
                f"found {national_count:,}"
            )

        # Check that Texas results are protected
        texas_count = con.execute("""
            SELECT COUNT(*) FROM storm_outliers_tx
        """).fetchall()[0][0]

        if texas_count != EXPECTED_TEXAS_OUTLIERS:
            raise SystemExit(
                "Texas outlier backup count does not match."
            )

        print("National data verified:", f"{national_count:,}")
        print("Texas outlier backup verified:", f"{texas_count:,}")

        # Read storms where damage is known
        print("\nLoading national storm data...")

        storms = con.execute("""
            SELECT
                event_id,
                state,
                event_type,
                year,
                damage_total_usd,

                COALESCE(deaths_direct, 0)
                + COALESCE(deaths_indirect, 0)
                    AS deaths,

                COALESCE(injuries_direct, 0)
                + COALESCE(injuries_indirect, 0)
                    AS injuries,

                date_diff(
                    'second',
                    begin_timestamp,
                    end_timestamp
                ) / 3600.0 AS duration_hours

            FROM storm_clean

            WHERE damage_total_usd IS NOT NULL
        """).df()

        known_count = len(storms)

        # Remove rows with invalid features
        valid = (
            storms["event_id"].notna()
            & storms["damage_total_usd"].ge(0)
            & storms["deaths"].ge(0)
            & storms["injuries"].ge(0)
            & storms["duration_hours"].notna()
            & storms["duration_hours"].ge(0)
        )

        storms = storms.loc[valid].copy()

        if storms.empty:
            raise SystemExit("No valid storms found.")

        print("Known-damage events:", f"{known_count:,}")
        print("Valid events:", f"{len(storms):,}")
        print(
            "Excluded:",
            f"{known_count - len(storms):,}"
        )

        # Log transformations
        storms["log_damage"] = np.log1p(
            storms["damage_total_usd"]
        )

        storms["log_duration"] = np.log1p(
            storms["duration_hours"]
        )

        # Check all features are valid numbers
        x = storms[FEATURES]

        if not np.isfinite(
            x.to_numpy(dtype=float)
        ).all():
            raise SystemExit("Invalid values in feature matrix.")

        # ----------------------------------
        # Model 1: All storms together
        # ----------------------------------

        print("\nTraining national Isolation Forest...")

        model = make_model()

        storms["is_outlier"] = (
            model.fit_predict(x) == -1
        )

        # Higher score means more unusual
        storms["anomaly_score"] = -model.score_samples(x)

        storms = storms.sort_values(
            ["anomaly_score", "event_id"],
            ascending=[False, True],
            kind="stable"
        ).reset_index(drop=True)

        storms["anomaly_rank"] = np.arange(
            1, len(storms) + 1
        )

        national_flagged = int(
            storms["is_outlier"].sum()
        )

        print("National scored:", f"{len(storms):,}")
        print("National flagged:", f"{national_flagged:,}")

        # ----------------------------------
        # Model 2: Separate storm types
        # ----------------------------------

        print("\nTraining models by event type...")

        # Missing means the type model was skipped
        storms["type_score"] = np.nan
        storms["type_flag"] = None
        storms["type_rank"] = np.nan

        trained_types = 0
        skipped_types = 0

        # Don't drop missing event types from the overall results
        groups = storms.groupby(
            "event_type",
            dropna=True,
            sort=True
        )

        for event_type, group in groups:

            count = len(group)

            if count < MIN_TYPE_ROWS:
                print(
                    f"Skipping {event_type}: "
                    f"only {count:,} events"
                )
                skipped_types += 1
                continue

            # Train using only this event type
            type_model = make_model()
            type_x = group[FEATURES]

            predictions = type_model.fit_predict(type_x)
            scores = -type_model.score_samples(type_x)

            storms.loc[group.index, "type_score"] = scores

            storms.loc[group.index, "type_flag"] = (
                predictions == -1
            )

            # Rank storms within this event type
            order = np.argsort(-scores, kind="stable")
            ranks = np.empty(count, dtype=int)
            ranks[order] = np.arange(1, count + 1)

            storms.loc[group.index, "type_rank"] = ranks

            flagged = int((predictions == -1).sum())

            print(
                f"{event_type}: "
                f"{count:,} scored, "
                f"{flagged:,} flagged"
            )

            trained_types += 1

        print("\nEvent types trained:", trained_types)
        print("Event types skipped:", skipped_types)

        # ----------------------------------
        # Save the results
        # ----------------------------------

        print("\nSaving national outlier results...")

        result = storms[[
            "event_id",
            "state",
            "event_type",
            "year",
            "anomaly_score",
            "anomaly_rank",
            "is_outlier",
            "type_score",
            "type_flag",
            "type_rank",
            "log_damage",
            "damage_total_usd",
            "deaths",
            "injuries",
            "duration_hours",
            "log_duration"
        ]].copy()

        con.register("outlier_results", result)

        # Save in a transaction
        con.execute("BEGIN TRANSACTION")

        try:

            con.execute("""
                CREATE OR REPLACE TABLE storm_outliers AS
                SELECT
                    CAST(event_id AS BIGINT) AS event_id,
                    CAST(state AS VARCHAR) AS state,
                    CAST(event_type AS VARCHAR) AS event_type,
                    CAST(year AS INTEGER) AS year,

                    CAST(anomaly_score AS DOUBLE)
                        AS anomaly_score,

                    CAST(anomaly_rank AS BIGINT)
                        AS anomaly_rank,

                    CAST(is_outlier AS BOOLEAN)
                        AS is_outlier,

                    CAST(type_score AS DOUBLE)
                        AS type_score,

                    CAST(type_flag AS BOOLEAN)
                        AS type_flag,

                    CAST(type_rank AS BIGINT)
                        AS type_rank,

                    CAST(log_damage AS DOUBLE)
                        AS log_damage,

                    CAST(damage_total_usd AS DOUBLE)
                        AS damage_total_usd,

                    CAST(deaths AS INTEGER) AS deaths,
                    CAST(injuries AS INTEGER) AS injuries,

                    CAST(duration_hours AS DOUBLE)
                        AS duration_hours,

                    CAST(log_duration AS DOUBLE)
                        AS log_duration

                FROM outlier_results
            """)

            saved_count = con.execute("""
                SELECT COUNT(*) FROM storm_outliers
            """).fetchall()[0][0]

            if saved_count != len(storms):
                raise ValueError("Saved row count does not match.")

            con.execute("COMMIT")

        except Exception:
            con.execute("ROLLBACK")
            raise

        finally:
            con.unregister("outlier_results")

        # ----------------------------------
        # Check the saved results
        # ----------------------------------

        total, flagged, type_scored, type_flagged = con.execute("""
            SELECT
                COUNT(*),

                COUNT(*) FILTER (
                    WHERE is_outlier
                ),

                COUNT(*) FILTER (
                    WHERE type_score IS NOT NULL
                ),

                COUNT(*) FILTER (
                    WHERE type_flag
                )

            FROM storm_outliers
        """).fetchall()[0]

        print("\nNational Isolation Forest finished!")

        print("Scored events:", f"{total:,}")

        print(
            "Overall outliers:",
            f"{flagged:,} ({flagged / total:.2%})"
        )

        print("Type-scored events:", f"{type_scored:,}")
        print("Type-specific outliers:", f"{type_flagged:,}")

        # ----------------------------------
        # Check the 50 costliest recent storms
        # ----------------------------------

        print("\nChecking 2023-2024 costly storms...")

        top_n, scored_n, overall_n, type_n = con.execute("""
            WITH top_damage AS (
                SELECT
                    event_id,
                    damage_total_usd

                FROM storm_clean

                WHERE year IN (2023, 2024)
                  AND damage_total_usd IS NOT NULL

                ORDER BY damage_total_usd DESC, event_id
                LIMIT 50
            )

            SELECT
                COUNT(*),
                COUNT(o.event_id),

                COUNT(*) FILTER (
                    WHERE o.is_outlier
                ),

                COUNT(*) FILTER (
                    WHERE o.type_flag
                )

            FROM top_damage t
            LEFT JOIN storm_outliers o
                USING (event_id)
        """).fetchall()[0]

        print("Costliest recent events:", top_n)
        print("Successfully scored:", scored_n)

        print(
            f"{overall_n} of {top_n} costliest recent storms "
            "were overall outliers."
        )

        print(
            f"{type_n} of {top_n} costliest recent storms "
            "were type-specific outliers."
        )

        if scored_n != top_n or top_n != 50:
            print(
                "Warning: some costly events were not scored."
            )

        # ----------------------------------
        # Print top 10 overall anomalies
        # ----------------------------------

        print("\nTop 10 national anomalies:")

        rows = con.execute("""
            SELECT
                anomaly_rank,
                event_id,
                state,
                event_type,
                anomaly_score,
                damage_total_usd,
                deaths,
                injuries,
                duration_hours

            FROM storm_outliers

            WHERE is_outlier

            ORDER BY anomaly_rank
            LIMIT 10
        """).fetchall()

        for row in rows:

            rank, event_id, state, event_type, score, \
                damage, deaths, injuries, hours = row

            print(
                f"{rank}. {event_type} ({state}), "
                f"event {event_id}, "
                f"score={score:.4f}, "
                f"damage=${damage:,.0f}, "
                f"deaths={deaths}, "
                f"injuries={injuries}, "
                f"hours={hours:.1f}"
            )

        print("\nSaved table: storm_outliers")
        print("Texas backup: storm_outliers_tx (unchanged)")


if __name__ == "__main__":
    main()
