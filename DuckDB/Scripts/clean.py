"""
    What clean.py will do:
Connect to the same storm.duckdb.
CREATE OR REPLACE TABLE storm_clean AS SELECT ... FROM storm_raw WHERE STATE = '<your pilot state>'. It reads from storm_raw, not from the CSV files.
In that SELECT, convert damage text to dollars, parse the two date columns, map F and EF to one 0 to 5 scale, leave out the near-empty columns, and add a missing-location flag.
Print checkpoints: row count, the percentage of rows where damage parsed, any dates that failed to parse, and the distinct event types.

"""
import sys
import duckdb
from gather import DATA_DIR


def main():
    state = sys.argv[1].strip().upper() if len(sys.argv) > 1 else "TEXAS"
    db_path = DATA_DIR / "storm.duckdb"

    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}")

    with duckdb.connect(str(db_path)) as con:
        con.execute("""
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
                    TRY_CAST(INJURIES_DIRECT AS INTEGER) AS injuries_direct,
                    TRY_CAST(INJURIES_INDIRECT AS INTEGER) AS injuries_indirect,
                    TRY_CAST(DEATHS_DIRECT AS INTEGER) AS deaths_direct,
                    TRY_CAST(DEATHS_INDIRECT AS INTEGER) AS deaths_indirect,
                    TRY_STRPTIME(CAST(BEGIN_DATE_TIME AS VARCHAR), '%d-%b-%y %H:%M:%S') AS begin_timestamp,
                    TRY_STRPTIME(CAST(END_DATE_TIME AS VARCHAR), '%d-%b-%y %H:%M:%S') AS end_timestamp,
                    TRY_CAST(NULLIF(REGEXP_EXTRACT(UPPER(TRIM(CAST(TOR_F_SCALE AS VARCHAR))), '^(?:EF|F)([0-5])$', 1), '') AS INTEGER) AS tornado_scale,
                    CASE
                        WHEN NULLIF(TRIM(CAST(DAMAGE_PROPERTY AS VARCHAR)), '') IS NULL THEN NULL
                        ELSE TRY_CAST(REGEXP_EXTRACT(UPPER(TRIM(CAST(DAMAGE_PROPERTY AS VARCHAR))), '^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE)
                             * CASE RIGHT(UPPER(TRIM(CAST(DAMAGE_PROPERTY AS VARCHAR))), 1)
                                 WHEN 'K' THEN 1000
                                 WHEN 'M' THEN 1000000
                                 WHEN 'B' THEN 1000000000
                                 ELSE 1
                               END
                    END AS damage_property_usd,
                    CASE
                        WHEN NULLIF(TRIM(CAST(DAMAGE_CROPS AS VARCHAR)), '') IS NULL THEN NULL
                        ELSE TRY_CAST(REGEXP_EXTRACT(UPPER(TRIM(CAST(DAMAGE_CROPS AS VARCHAR))), '^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE)
                             * CASE RIGHT(UPPER(TRIM(CAST(DAMAGE_CROPS AS VARCHAR))), 1)
                                 WHEN 'K' THEN 1000
                                 WHEN 'M' THEN 1000000
                                 WHEN 'B' THEN 1000000000
                                 ELSE 1
                               END
                    END AS damage_crops_usd
                FROM storm_raw
                WHERE UPPER(TRIM(STATE)) = ?
            )
            SELECT *,
                   MONTH(begin_timestamp) AS month,
                   (begin_lat IS NOT NULL AND begin_lon IS NOT NULL) AS has_location,
                   CASE
                       WHEN damage_property_usd IS NULL AND damage_crops_usd IS NULL THEN NULL
                       ELSE COALESCE(damage_property_usd, 0) + COALESCE(damage_crops_usd, 0)
                   END AS damage_total_usd
            FROM cleaned
        """, [state])

        count, damage_count, missing_dates = con.execute("""
            SELECT COUNT(*),
                   COUNT(*) FILTER (WHERE damage_property_usd IS NOT NULL OR damage_crops_usd IS NOT NULL),
                   COUNT(*) FILTER (WHERE begin_timestamp IS NULL)
            FROM storm_clean
        """).fetchall()[0]

        print(f"Database: {db_path}")
        print(f"Pilot state: {state}")
        print(f"storm_clean rows: {count:,}")
        print(f"Damage converted: {damage_count / count * 100:.1f}%" if count else "Damage converted: n/a (no rows)")
        print(f"Missing begin timestamps: {missing_dates:,}")
        print("Event types:")
        for event_type, total in con.execute("""
            SELECT event_type, COUNT(*) FROM storm_clean
            GROUP BY event_type ORDER BY COUNT(*) DESC, event_type
        """).fetchall():
            print(f"  {event_type}: {total:,}")


if __name__ == "__main__":
    main()