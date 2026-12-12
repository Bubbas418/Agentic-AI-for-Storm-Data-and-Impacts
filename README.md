# Agentic AI for Storm Data and Impacts

CSE 4705: Artificial Intelligence, University of Connecticut, Fall 2026  
**Team:** Michael Saehrig (data, models, and tools) and Eduardo Merchan (agent and evaluation)

An agent that answers questions about NOAA storm events by choosing an appropriate analysis tool, checking the result, and citing NCEI event IDs. It supports Claude and Llama 3.1 8B with SQL lookup, Apriori patterns, Isolation Forest anomalies, LightGBM severity prediction, narrative retrieval, and live National Weather Service alerts. It can also refuse questions that the available data cannot answer.

## Final results

We evaluated on **120 held-out questions**: 20 each of lookups, counts, rankings, patterns, outliers, and unanswerable questions. Of these, 39 concerned Texas and 81 covered national records. Answers were hand-graded using rules defined before the final runs.

| Setup | Claude (score / 100) | Llama 3.1 8B (score / 100) |
|---|---:|---:|
| No tools | 16.7 (30-question practice set) | 5.8 (120-question test set) |
| One-shot SQL | 77.5 | 31.0 |
| Full agent | **95.8** | 34.8 |

- Claude full agent: **98.3%** correct first-tool selection, **0.8%** unsupported claims, and **18/20** correct refusals.
- On 36 questions needing pattern, outlier, or narrative tools, Claude improved from **34.7** (one-shot SQL) to **97.2** (agent).
- National LightGBM, with location: **macro F1 0.429**, **severe recall 54.8%**. Severe precision was about **6.2%**, so this classifier is not an official warning system.
- Direct saved-model inference matched **20/20** historical predictions; the agent-level check found Claude **15/15** and Llama **14/15** correct severity reports among storms with stored predictions.

The no-tools scores above are drawn from **different evaluation sets** and must not be treated as a controlled head-to-head comparison. The full tool-removal ablations and the full Claude mistake-log test were not completed.

## Dataset and availability

- **Source:** NOAA NCEI Storm Events detail records from 1996 through 2024, 29 annual files.
- **National cleaned dataset:** 1,708,370 events, 69 reporting areas, 56 event types.
- **Severity labels:** custom impact classes derived from reported damage and casualties; 561,979 events remain unlabeled rather than treating missing damage as zero.
- **Narrative index:** 1,599,504 records, each represented by a 384-dimensional MiniLM embedding.
- **Storage:** Six national result tables are hosted in Supabase with `_national` names. The Texas pilot tables are preserved separately. The local DuckDB database, trained model files, and the local narrative index are not included in ordinary Git history.

For raw-data sources, table names, rebuild commands, and model/index handoff details, see [docs/DATA.md](docs/DATA.md). Access to the Supabase project and non-Git artifacts requires the project maintainers' permission.

## Repository structure

| Path | Contents |
|---|---|
| `DuckDB/Scripts/` | `gather.py`, `clean.py`, `label_severity.py`, exploration and Supabase upload scripts |
| `tools/` | Apriori, Isolation Forest, LightGBM training and inference, narrative search, NWS alerts, backup, and national upload scripts |
| `agent/` | `storm_agent.py` tool-calling loop and `mistake_log.md` |
| `eval/` | Practice and held-out questions, gold-answer SQL, runners, and grading materials |
| `results/`, `resultsv1/` | Saved evaluation answers, grades, and earlier run results |
| `docs/` | Dataset documentation and final submission artifacts |

## Setup

Use Python 3.11 or a compatible Python version. From the repository root:

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `.env` with your own credentials. Never commit it. The supported connection settings are documented in `.env.example`. Claude requires an Anthropic API key; Llama requires an installed Ollama runtime and the `llama3.1:8b` model. Database-backed tools require access to the shared Supabase project, or a compatible local DuckDB file.

### Rebuild the national data locally

Download the 29 NOAA annual detail CSV archives into `~/storm-data/raw` before running `gather.py`; the script loads **existing files** rather than downloading them. Then:

```powershell
python DuckDB/Scripts/gather.py
python DuckDB/Scripts/clean.py --all-states
python DuckDB/Scripts/label_severity.py
python tools/apriori_patterns.py
python tools/isolation_outliers.py
python tools/severity_model.py
```

These scripts rebuild local derived tables and model artifacts. Read each script before running it against data you want to preserve. The national uploader uses separate `_national` tables, while `DuckDB/Scripts/load_supabase.py` replaces unsuffixed tables and must **not** be used to refresh the national dataset by accident.

For a national upload, use `python tools/upload_national.py --check` followed by selected `python tools/upload_national.py <table>` commands for the small tables. `python -u tools/upload_national_clean.py` handles the large `storm_clean_national` transfer with resumable batches. Do not rerun uploads against an already provisioned project without checking what is present.

### Run tools and evaluation

```powershell
python tools/nws_alerts.py CT
python tools/narrative_search.py search "people trapped in vehicles during flooding" --mode semantic --k 5
python tools/severity_inference.py
python eval/run_agent.py --help
```

Narrative search requires the separately distributed `~/storm-data/narrative_index` files. Model inference requires the saved LightGBM model and category metadata under `~/storm-data`. The evaluation runner supports model, condition, question-set, and scope options; use `--help` for the actual arguments. The agent's database queries are read-only and enforce a timeout and response-row limit.

## Project milestones

- [x] Texas pilot and preserved midterm snapshots
- [x] National cleaning and both sets of severity labels
- [x] National Apriori, global/per-type Isolation Forest, and three LightGBM variants
- [x] Full local narrative embedding index and live NWS alert tool
- [x] Six national Supabase tables, validated by record counts
- [x] Agent with seven analytical tools and the optional mistake log
- [x] Practice questions, 120 held-out test questions, and graded final agent runs
- [x] Agent-level LightGBM output checks
- [ ] Full remove-one-tool ablations and full Claude mistake-log run (not completed)

## Documentation

- [Dataset details and handoff](docs/DATA.md)
- `docs/` contains the final report and presentation files when added by the team.
- [Security and responsible reporting](SECURITY.md)
- [AI use disclosure](AI_DISCLOSURE.md)
