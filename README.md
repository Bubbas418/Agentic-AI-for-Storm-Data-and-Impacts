# Agentic AI for Storm Data and Impacts

CSE 4705 (Artificial Intelligence), UConn, Fall 2026.
Team: Eduardo Merchan (Agent and Evaluation), Michael Saehrig (Data and Tools).

An agent (Claude, via the API) that answers questions about US storms and their impacts.
For each question it picks an analysis tool, runs it, and answers with the real NCEI
event IDs it relied on, so every answer can be checked against the data.

## Data

- **NOAA NCEI Storm Events Database** (core): yearly "details" bulk CSVs, 1996 to 2024,
  from https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/
  (29 files, about 1.7 million events, 51 columns, identical header in every year).
- **NWS Alerts API** (live layer): https://api.weather.gov, with past warnings from the
  Iowa Environmental Mesonet archive for replay testing.

Raw files and the DuckDB database are kept **outside the repo** (default
`C:\Users\mike\storm-data`) and are git-ignored.

## Design decisions (from the proposal)

- Time split: train 1996 to 2019, validate 2020 to 2022, test 2023 to 2024.
- Severity label: none / minor / significant / severe, from property damage, injuries
  and deaths. Cutoffs set from the data distribution.
- Model inputs use only information known before a storm (event type, magnitude,
  location, month). Damage, injuries, deaths, narratives and end times are never inputs.
- Damage strings such as `50.00K` are converted to dollars; blanks stay missing.

## Repo layout

| Folder | Owner | Contents |
|---|---|---|
| `DuckDB/Scripts/` | Michael | Data pipeline: load raw CSVs into DuckDB, clean, export to Supabase |
| `tools/` | Michael | Agent tools: LightGBM severity model, Apriori patterns, Isolation Forest outliers |
| `agent/` | Eduardo | Claude agent, tool selection, mistake log |
| `eval/` | Both | Gold-standard test set (150 questions, SQL-checked answers), scoring scripts |
| `results/` | Both | Metrics tables and figures |
| `docs/` | Both | Proposal, slides, reports |

## Setup

```
python -m pip install -r requirements.txt
copy .env.example .env      # then fill in keys; never commit .env
```

## Pipeline status

1. [x] Download NCEI details files 1996 to 2024
2. [x] `DuckDB/Scripts/gather.py`: load all files into table `storm_raw`
   (1,708,370 rows, 29 years, EVENT_ID unique)
3. [ ] `storm_clean` for the pilot state (damage to USD, timestamps, F/EF scale, location flag)
4. [ ] Load `storm_clean` into Supabase
5. [ ] Severity label, LightGBM and baselines (always most common, average by type)
6. [ ] Apriori and Isolation Forest tools
7. [ ] Narrative embeddings for search

## AI use

Course policy requires disclosure. See `AI_DISCLOSURE.md`.
