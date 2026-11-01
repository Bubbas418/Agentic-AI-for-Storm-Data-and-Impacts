"""
apriori_patterns.py: mine storm types that occur together in the same episode.

Basket = one NCEI episode (one weather system, EPISODE_ID).
Items  = the distinct event types recorded in that episode.
Example basket: {Hail, Thunderstorm Wind, Tornado}

Apriori works in two steps (as in lecture):
  1. Frequent itemsets: keep combinations whose support >= MIN_SUPPORT.
     Pruning: a combination can only be frequent if every smaller subset of it
     is frequent, so most candidates are never counted.
  2. Rules A -> B from those itemsets, kept when confidence >= MIN_CONFIDENCE.

  support(A,B)    = share of episodes containing both A and B
  confidence(A->B)= support(A,B) / support(A)   ("when A happens, how often B does")
  lift(A->B)      = confidence / support(B)     (> 1: together more than chance)

Uses all years (this is a descriptive tool, not the severity model, so there is
no train/test split). Writes two DuckDB tables, storm_itemsets and storm_patterns,
then load them with:  python DuckDB/Scripts/load_supabase.py storm_itemsets storm_patterns
"""
from pathlib import Path

import duckdb
import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules

DB_PATH = Path.home() / "storm-data" / "storm.duckdb"
MIN_SUPPORT = 0.01      # itemset must appear in at least 1% of episodes
MIN_CONFIDENCE = 0.30   # rule must hold at least 30% of the time
MAX_LEN = 4             # largest combination to consider


def as_text(items):
    return " + ".join(sorted(items))


def main():
    if not DB_PATH.is_file():
        raise SystemExit(f"Database not found: {DB_PATH}")

    with duckdb.connect(str(DB_PATH)) as con:
        pairs = con.execute("""
            SELECT DISTINCT episode_id, event_type
            FROM storm_clean
            WHERE episode_id IS NOT NULL AND event_type IS NOT NULL
        """).df()

        # One row per episode, one True/False column per event type.
        baskets = pd.crosstab(pairs["episode_id"], pairs["event_type"]).astype(bool)
        n_episodes = len(baskets)
        multi = int((baskets.sum(axis=1) >= 2).sum())
        print(f"Episodes (baskets): {n_episodes:,}  |  event types (items): {baskets.shape[1]}")
        print(f"Episodes with 2+ event types: {multi:,} ({multi / n_episodes:.1%})")

        itemsets = apriori(baskets, min_support=MIN_SUPPORT, use_colnames=True, max_len=MAX_LEN)
        itemsets["size"] = itemsets["itemsets"].apply(len)
        rules = association_rules(itemsets, num_itemsets=n_episodes,
                                  metric="confidence", min_threshold=MIN_CONFIDENCE)

        itemsets_out = pd.DataFrame({
            "itemset": itemsets["itemsets"].apply(as_text),
            "size": itemsets["size"],
            "support": itemsets["support"].round(4),
            "episode_count": (itemsets["support"] * n_episodes).round().astype(int),
        }).sort_values(["size", "support"], ascending=[True, False])

        rules_out = pd.DataFrame({
            "antecedents": rules["antecedents"].apply(as_text),
            "consequents": rules["consequents"].apply(as_text),
            "support": rules["support"].round(4),
            "confidence": rules["confidence"].round(4),
            "lift": rules["lift"].round(3),
            "episode_count": (rules["support"] * n_episodes).round().astype(int),
        }).sort_values(["lift", "confidence"], ascending=False)
        rules_out.insert(0, "rule_rank", range(1, len(rules_out) + 1))

        con.register("itemsets_df", itemsets_out)
        con.register("rules_df", rules_out)
        con.execute("CREATE OR REPLACE TABLE storm_itemsets AS SELECT * FROM itemsets_df")
        con.execute("CREATE OR REPLACE TABLE storm_patterns AS SELECT * FROM rules_df")

    print(f"\nmin_support={MIN_SUPPORT}, min_confidence={MIN_CONFIDENCE}, max_len={MAX_LEN}")
    print(f"Frequent itemsets: {len(itemsets_out)} "
          f"(by size: {itemsets_out['size'].value_counts().sort_index().to_dict()})")
    print(f"Rules: {len(rules_out)}")
    print("\nTop multi-type itemsets by support:")
    print(itemsets_out[itemsets_out["size"] >= 2].head(10).to_string(index=False))
    print("\nTop rules by lift:")
    print(rules_out.head(15).to_string(index=False))


if __name__ == "__main__":
    main()