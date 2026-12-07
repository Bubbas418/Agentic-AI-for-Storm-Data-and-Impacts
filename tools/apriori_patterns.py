
"""
apriori_patterns.py

Find storm types that happen together in the same episode.

This version uses all states instead of only Texas.

Each basket is one storm episode.
We combine state and episode_id so episodes from different
states don't accidentally get mixed together.

Example basket:
    {Hail, Thunderstorm Wind, Tornado}

Apriori finds:
1. Frequent combinations of storm types.
2. Association rules between those storm types.

The results are saved in:
    storm_itemsets
    storm_patterns

The old Texas results are saved separately in the _tx tables.
"""

from pathlib import Path

import duckdb
import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules


DB_PATH = Path.home() / "storm-data" / "storm.duckdb"

MIN_SUPPORT = 0.01
MIN_CONFIDENCE = 0.30
MAX_LEN = 4

EXPECTED_ROWS = 1_708_370


def as_text(items):
    """Turn a set of storm types into readable text."""
    return " + ".join(sorted(items))


def main():

    if not DB_PATH.is_file():
        raise SystemExit("Database not found: " + str(DB_PATH))

    with duckdb.connect(str(DB_PATH)) as con:

        # Check that the national dataset is loaded
        count = con.execute("""
            SELECT COUNT(*) FROM storm_clean
        """).fetchall()[0][0]

        if count != EXPECTED_ROWS:
            raise SystemExit(
                f"Expected {EXPECTED_ROWS:,} national rows, "
                f"found {count:,}"
            )

        # Check the Texas Apriori results are still saved
        texas_itemsets = con.execute("""
            SELECT COUNT(*) FROM storm_itemsets_tx
        """).fetchall()[0][0]

        texas_rules = con.execute("""
            SELECT COUNT(*) FROM storm_patterns_tx
        """).fetchall()[0][0]

        if texas_itemsets != 29 or texas_rules != 25:
            raise SystemExit(
                "Texas Apriori backup counts are incorrect."
            )

        print("National data verified:", f"{count:,}")
        print("Texas Apriori backups verified.")

        # Check whether episode IDs are shared across states
        reused = con.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT episode_id
                FROM storm_clean
                WHERE episode_id IS NOT NULL
                GROUP BY episode_id
                HAVING COUNT(DISTINCT state) > 1
            )
        """).fetchall()[0][0]

        print("Episode IDs used in multiple states:", reused)

        # Read the storm types for each episode
        print("\nLoading episode data...")

        pairs = con.execute("""
            SELECT DISTINCT

                COALESCE(
                    CAST(state_fips AS VARCHAR),
                    UPPER(TRIM(state))
                )
                || '_'
                || CAST(episode_id AS VARCHAR)
                    AS episode_key,

                event_type

            FROM storm_clean

            WHERE episode_id IS NOT NULL
              AND event_type IS NOT NULL
              AND state IS NOT NULL
        """).df()

        if pairs.empty:
            raise SystemExit("No episode data found.")

        # Make baskets: rows are episodes, columns are event types
        print("Creating baskets...")

        baskets = pd.crosstab(
            pairs["episode_key"],
            pairs["event_type"]
        ).astype(bool)

        n_episodes = len(baskets)

        multi = int(
            (baskets.sum(axis=1) >= 2).sum()
        )

        print(
            f"Episodes: {n_episodes:,}"
        )

        print(
            f"Event types: {baskets.shape[1]}"
        )

        print(
            f"Episodes with 2+ event types: "
            f"{multi:,} ({multi / n_episodes:.1%})"
        )

        # Find frequent combinations
        print("\nRunning Apriori...")

        itemsets = apriori(
            baskets,
            min_support=MIN_SUPPORT,
            use_colnames=True,
            max_len=MAX_LEN
        )

        if itemsets.empty:
            raise SystemExit(
                "No frequent itemsets found. "
                "No tables were replaced."
            )

        itemsets["size"] = itemsets["itemsets"].apply(len)

        # Make association rules
        print("Finding association rules...")

        rules = association_rules(
            itemsets,
            num_itemsets=n_episodes,
            metric="confidence",
            min_threshold=MIN_CONFIDENCE
        )

        # Format the itemsets table
        itemsets_out = pd.DataFrame({
            "itemset": itemsets["itemsets"].apply(as_text),
            "size": itemsets["size"],
            "support": itemsets["support"].round(4),
            "episode_count": (
                itemsets["support"] * n_episodes
            ).round().astype(int)
        })

        itemsets_out = itemsets_out.sort_values(
            ["size", "support"],
            ascending=[True, False]
        )

        # Format the rules table
        if rules.empty:

            print("No association rules met the confidence cutoff.")

            rules_out = pd.DataFrame({
                "rule_rank": pd.Series(dtype="int64"),
                "antecedents": pd.Series(dtype="str"),
                "consequents": pd.Series(dtype="str"),
                "support": pd.Series(dtype="float64"),
                "confidence": pd.Series(dtype="float64"),
                "lift": pd.Series(dtype="float64"),
                "episode_count": pd.Series(dtype="int64")
            })

        else:

            rules_out = pd.DataFrame({
                "antecedents": rules["antecedents"].apply(as_text),
                "consequents": rules["consequents"].apply(as_text),
                "support": rules["support"].round(4),
                "confidence": rules["confidence"].round(4),
                "lift": rules["lift"].round(3),
                "episode_count": (
                    rules["support"] * n_episodes
                ).round().astype(int)
            })

            rules_out = rules_out.sort_values(
                ["lift", "confidence"],
                ascending=False
            )

            rules_out.insert(
                0,
                "rule_rank",
                range(1, len(rules_out) + 1)
            )

        # Save results to DuckDB
        print("\nSaving national results...")

        con.register("itemsets_df", itemsets_out)
        con.register("rules_df", rules_out)

        # Save both tables together so a failure doesn't
        # leave only one table updated
        con.execute("BEGIN TRANSACTION")

        try:

            con.execute("""
                CREATE OR REPLACE TABLE storm_itemsets AS
                SELECT * FROM itemsets_df
            """)

            con.execute("""
                CREATE OR REPLACE TABLE storm_patterns AS
                SELECT * FROM rules_df
            """)

            saved_itemsets = con.execute("""
                SELECT COUNT(*) FROM storm_itemsets
            """).fetchall()[0][0]

            saved_rules = con.execute("""
                SELECT COUNT(*) FROM storm_patterns
            """).fetchall()[0][0]

            if saved_itemsets != len(itemsets_out):
                raise ValueError("Itemset count mismatch.")

            if saved_rules != len(rules_out):
                raise ValueError("Rule count mismatch.")

            con.execute("COMMIT")

        except Exception:
            con.execute("ROLLBACK")
            raise

    # Print the results
    print("\nNational Apriori finished!")

    print(
        f"Minimum support: {MIN_SUPPORT}"
    )

    print(
        f"Minimum confidence: {MIN_CONFIDENCE}"
    )

    print(
        f"Maximum itemset size: {MAX_LEN}"
    )

    print(
        f"Frequent itemsets: {len(itemsets_out)}"
    )

    print(
        f"Association rules: {len(rules_out)}"
    )

    print("\nTop multi-type itemsets:")

    print(
        itemsets_out[
            itemsets_out["size"] >= 2
        ].head(10).to_string(index=False)
    )

    print("\nTop association rules:")

    print(
        rules_out.head(15).to_string(index=False)
    )


if __name__ == "__main__":
    main()
