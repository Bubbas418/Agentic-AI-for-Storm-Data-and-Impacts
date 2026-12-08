
"""Clean the NOAA storm data in DuckDB.

By default this cleans Texas only.
Use --all-states to clean the entire country.

Examples:
    python DuckDB/Scripts/clean.py
    python DuckDB/Scripts/clean.py --all-states
"""

import argparse
import duckdb
from gather import DATA_DIR


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--all-states",
        action="store_true",
        help="Clean storms from every state"
    )
    parser.add_argument(
        "--state",
        default="TEXAS",
        help="State to clean if not using --all-states"
    )

    args = parser.parse_args()

    db_path = DATA_DIR / "storm.duckdb"
    state = args.state.upper().strip()

    # Check which data we are cleaning
    if args.all_states:
        print("Cleaning all states...")
    else:
        print("Cleaning state:", state)

    with duckdb.connect(str(db_path)) as con:

        # The optional filter keeps the Texas version working
        where_clause = ""

        if not args.all_states:
            where_clause = "WHERE UPPER(TRIM(STATE)) = ?"

        sql = f"""
            CREATE OR REPLACE TABLE storm_clean AS

            WITH cleaned AS (
                SELECT
                    EVENT_ID AS event_id,
                    EPISODE_ID AS episode_id,
                    STATE AS state,
                    YEAR AS year,
                    EVENT_TYPE AS event_type,

                    CZ_TYPE AS cz_type,
                    CZ_FIPS AS cz_fips,
                    CZ_NAME AS cz_name,
                    STATE_FIPS AS state_fips,
                    WFO AS wfo,
                    CZ_TIMEZONE AS cz_timezone,

                    -- Unique location identifier for national data
                    CASE
                        WHEN STATE_FIPS IS NOT NULL
                         AND CZ_TYPE IS NOT NULL
                         AND CZ_FIPS IS NOT NULL
                        THEN
                            LPAD(
                                CAST(STATE_FIPS AS VARCHAR),
                                2, '0'
                            )
                            || '_'
                            || UPPER(TRIM(CAST(CZ_TYPE AS VARCHAR)))
                            || '_'
                            || LPAD(
                                CAST(CZ_FIPS AS VARCHAR),
                                3, '0'
                            )
                        ELSE NULL
                    END AS location_id,

                    BEGIN_LOCATION AS begin_location,
                    END_LOCATION AS end_location,
                    SOURCE AS source,

                    EVENT_NARRATIVE AS event_narrative,
                    EPISODE_NARRATIVE AS episode_narrative,

                    FLOOD_CAUSE AS flood_cause,

                    TRY_CAST(TOR_LENGTH AS DOUBLE) AS tor_length,
                    TRY_CAST(TOR_WIDTH AS DOUBLE) AS tor_width,

                    TRY_CAST(BEGIN_LAT AS DOUBLE) AS begin_lat,
                    TRY_CAST(BEGIN_LON AS DOUBLE) AS begin_lon,
                    TRY_CAST(END_LAT AS DOUBLE) AS end_lat,
                    TRY_CAST(END_LON AS DOUBLE) AS end_lon,

                    TRY_CAST(MAGNITUDE AS DOUBLE) AS magnitude,
                    MAGNITUDE_TYPE AS magnitude_type,

                    TRY_CAST(INJURIES_DIRECT AS INTEGER)
                        AS injuries_direct,
                    TRY_CAST(INJURIES_INDIRECT AS INTEGER)
                        AS injuries_indirect,

                    TRY_CAST(DEATHS_DIRECT AS INTEGER)
                        AS deaths_direct,
                    TRY_CAST(DEATHS_INDIRECT AS INTEGER)
                        AS deaths_indirect,

                    TRY_STRPTIME(
                        CAST(BEGIN_DATE_TIME AS VARCHAR),
                        '%d-%b-%y %H:%M:%S'
                    ) AS begin_timestamp,

                    TRY_STRPTIME(
                        CAST(END_DATE_TIME AS VARCHAR),
                        '%d-%b-%y %H:%M:%S'
                    ) AS end_timestamp,

                    TRY_CAST(
                        NULLIF(
                            REGEXP_EXTRACT(
                                UPPER(TRIM(CAST(TOR_F_SCALE AS VARCHAR))),
                                '^(?:EF|F)([0-5])$',
                                1
                            ),
                            ''
                        ) AS INTEGER
                    ) AS tornado_scale,

                    -- Convert property damage into dollars
                    CASE
                        WHEN NULLIF(
                            TRIM(CAST(DAMAGE_PROPERTY AS VARCHAR)),
                            ''
                        ) IS NULL
                        THEN NULL
                        ELSE
                            TRY_CAST(
                                REGEXP_EXTRACT(
                                    UPPER(TRIM(CAST(DAMAGE_PROPERTY AS VARCHAR))),
                                    '^([0-9]+(?:\\.[0-9]+)?)',
                                    1
                                ) AS DOUBLE
                            )
                            *
                            CASE RIGHT(
                                UPPER(TRIM(CAST(DAMAGE_PROPERTY AS VARCHAR))),
                                1
                            )
                                WHEN 'K' THEN 1000
                                WHEN 'M' THEN 1000000
                                WHEN 'B' THEN 1000000000
                                ELSE 1
                            END
                    END AS damage_property_usd,

                    -- Convert crop damage into dollars
                    CASE
                        WHEN NULLIF(
                            TRIM(CAST(DAMAGE_CROPS AS VARCHAR)),
                            ''
                        ) IS NULL
                        THEN NULL
                        ELSE
                            TRY_CAST(
                                REGEXP_EXTRACT(
                                    UPPER(TRIM(CAST(DAMAGE_CROPS AS VARCHAR))),
                                    '^([0-9]+(?:\\.[0-9]+)?)',
                                    1
                                ) AS DOUBLE
                            )
                            *
                            CASE RIGHT(
                                UPPER(TRIM(CAST(DAMAGE_CROPS AS VARCHAR))),
                                1
                            )
                                WHEN 'K' THEN 1000
                                WHEN 'M' THEN 1000000
                                WHEN 'B' THEN 1000000000
                                ELSE 1
                            END
                    END AS damage_crops_usd

                FROM storm_raw
                {where_clause}
            )

            SELECT
                *,
                MONTH(begin_timestamp) AS month,

                (
                    begin_lat IS NOT NULL
                    AND begin_lon IS NOT NULL
                ) AS has_location,

                CASE
                    WHEN damage_property_usd IS NULL
                     AND damage_crops_usd IS NULL
                    THEN NULL
                    ELSE
                        COALESCE(damage_property_usd, 0)
                        + COALESCE(damage_crops_usd, 0)
                END AS damage_total_usd

            FROM cleaned
        """

        # Texas uses a parameter, national mode does not
        if args.all_states:
            con.execute(sql)
        else:
            con.execute(sql, [state])

        # Main checkpoints
        count, damage_count, missing_dates = con.execute("""
            SELECT
                COUNT(*),
                COUNT(*) FILTER (
                    WHERE damage_property_usd IS NOT NULL
                       OR damage_crops_usd IS NOT NULL
                ),
                COUNT(*) FILTER (
                    WHERE begin_timestamp IS NULL
                )
            FROM storm_clean
        """).fetchall()[0]

        print("\nDatabase:", db_path)
        print(f"storm_clean rows: {count:,}")

        if count:
            print(
                f"Damage converted: "
                f"{damage_count / count * 100:.1f}%"
            )

        print(f"Missing begin timestamps: {missing_dates:,}")

        # Check how many states and locations we have
        states, locations, missing_locations = con.execute("""
            SELECT
                COUNT(DISTINCT state),
                COUNT(DISTINCT location_id),
                COUNT(*) FILTER (WHERE location_id IS NULL)
            FROM storm_clean
        """).fetchall()[0]

        print(f"States/territories: {states:,}")
        print(f"Unique locations: {locations:,}")
        print(f"Missing location IDs: {missing_locations:,}")

        # Print event types
        print("\nEvent types:")

        for event_type, total in con.execute("""
            SELECT event_type, COUNT(*)
            FROM storm_clean
            GROUP BY event_type
            ORDER BY COUNT(*) DESC, event_type
        """).fetchall():

            print(f"  {event_type}: {total:,}")

        # Show the five states with the most events
        print("\nTop 5 states:")

        for state_name, total in con.execute("""
            SELECT state, COUNT(*)
            FROM storm_clean
            GROUP BY state
            ORDER BY COUNT(*) DESC
            LIMIT 5
        """).fetchall():

            print(f"  {state_name}: {total:,}")

    print("\nCleaning finished!")


if __name__ == "__main__":
    main()
