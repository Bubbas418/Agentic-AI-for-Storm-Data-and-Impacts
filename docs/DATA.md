# Dataset, model artifacts, and rebuild instructions

## Original data

The NOAA NCEI Storm Events Database provides yearly storm detail files. The project uses **29 CSV archives covering 1996 to 2024**.

- Details: https://www.ncei.noaa.gov/access/storm-events-database/database-details
- Public annual archives: https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/

Place all 29 `StormEvents_details-...csv.gz` archives in `~/storm-data/raw` (on Windows, `C:\Users\<username>\storm-data\raw`). `gather.py` expects the archives to exist and does not download them itself.

## Processed data

| Item | Verified value |
|---|---:|
| National storm events | 1,708,370 |
| Reporting areas | 69 |
| Event types | 56 |
| Distinct national location IDs | 8,436 |
| Labeled events | 1,146,391 |
| Unlabeled events | 561,979 |
| Full narrative index | 1,599,504 text records and 384-dimensional vectors |
| Training events, 1996-2019 | 873,095 |
| Validation events, 2020-2022 | 157,127 |
| Test events, 2023-2024 | 116,169 |

The data pipeline parses text damage such as `50.00K` into dollars, converts timestamps, normalizes F/EF tornado ratings, keeps narratives and geographic columns, and creates `location_id` from state FIPS, location type and location FIPS. Missing reported damage is **NULL**, not zero. Impact severity uses the custom primary $50K/$1M thresholds and a $12K/$300K sensitivity alternative.

### Download processed project artifacts

The complete processed dataset, trained LightGBM models,
and narrative embeddings are available in storm-handoff.zip.

[Download processed data (4.2 GB)](https://uconn-my.sharepoint.com/:u:/g/personal/mfs23006_uconn_edu/IQD9OSqLmVqlRqtoAzosrXGEAcvqGmC7qOsBv04U0KS0xH8?e=GWw6Ru)

A smaller sample is available at
[sample/storm_clean_sample.csv](../sample/storm_clean_sample.csv).

The sample contains 1,000 randomly selected rows from
the cleaned national storm dataset.

## Rebuild locally

Run from the repository root after installing `requirements.txt` and placing the NOAA archives in `~/storm-data/raw`:

```powershell
python DuckDB/Scripts/gather.py
python DuckDB/Scripts/clean.py --all-states
python DuckDB/Scripts/label_severity.py
python tools/apriori_patterns.py
python tools/isolation_outliers.py
python tools/severity_model.py
```

The DuckDB database is created at `~/storm-data/storm.duckdb`. These commands rebuild local tables. They are not a read-only inspection procedure. The Texas pilot is preserved in a separate backup and the `texas-midterm` Git tag.

To build the narrative index from cleaned data, use `python tools/narrative_search.py build --limit 0 --semantic` in a fresh local environment, or follow the tool's `--resume` instructions for an interrupted build. This requires Sentence Transformers and significant storage, and runs faster with CUDA-enabled PyTorch.

## Supabase tables

The shared project contains these verified national tables (the existing unsuffixed tables remain for the original Texas pilot):

| Table | Rows |
|---|---:|
| `storm_clean_national` | 1,708,370 |
| `storm_outliers_national` | 1,139,966 |
| `storm_predictions_national` | 116,169 |
| `storm_itemsets_national` | 28 |
| `storm_patterns_national` | 8 |
| `storm_model_metrics_national` | 5 |

National uploads used `tools/upload_national.py` for derived outputs and `tools/upload_national_clean.py` for batched, resumable loading of `storm_clean_national`. The older `DuckDB/Scripts/load_supabase.py` replaces the unsuffixed tables, so do not use it for a routine national refresh.

**Database access is not public.** Ask the project maintainers for permitted access. Do not add a database URL or password to documentation or issue threads.

## Model and narrative artifact handoff

The code on GitHub is not sufficient by itself to run the saved live model and local semantic-search tool. The runtime also needs:

```text
~/storm-data/
  severity_lgbm_national_primary.txt
  severity_categories_national_primary.json
  narrative_index/
    config.json
    metadata.sqlite
    vectors.npy
```

The trained no-location and sensitivity variants have their own similarly named model and category JSON files. A packaged copy of these artifacts is not provided in this repository. **The complete processed dataset, trained models, and narrative index are available through the OneDrive handoff link in the Processed data section above.** Never assume the large archive is available merely because the source code is public.

## Reproducibility notes

The full dataset requires substantial compute, disk, and remote database capacity. Semantic similarity retrieves candidate narratives, and the agent still needs to verify that each candidate supports the requested claim. NWS active alerts are live and therefore cannot be reproduced from a later API call without archived responses.

