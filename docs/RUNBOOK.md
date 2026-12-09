# Runbook

## Airflow (local, runs only while your PC and WSL are on)
Airflow lives in `.venv-airflow` (separate from the project `.venv`). Its data is in `airflow_home/` (git-ignored). The DAGs call `.venv/bin/yt`, so the project venv must exist.

```bash
cd ~/projects/youtube_automation
source airflow/env.sh            # sets AIRFLOW_HOME, timezone Asia/Kolkata, localhost-only UI
airflow db migrate               # first time only
airflow standalone               # scheduler + UI at http://127.0.0.1:8080 (login printed at startup)
```
- **Stop:** press Ctrl+C in that terminal.
- **Start unpausing:** DAGs start paused. Unpause `yt_daily_ingest` (09:30 IST) and `yt_snapshots_daily` (10:30 IST) in the UI.
- **Logs:** the UI (task -> Logs), or files under `airflow_home/logs/`. Each run also writes a row to BigQuery `ingestion_runs` (and `dq_results` for `yt dq run`).
- **Test one DAG without the scheduler:** `airflow dags test yt_daily_ingest` (this runs the real jobs against the dev dataset); `airflow dags test yt_snapshots_daily --conf '{"dry_run": true}'` is a plan-only run.

## Run a DAG by hand with a bigger window
UI: open `yt_daily_ingest` -> Trigger -> set `days` (for example 60). CLI:
```bash
airflow dags trigger yt_daily_ingest --conf '{"days": 60}'
```

## Keep it running
Airflow runs inside WSL, so WSL must stay on: the DAGs do not fire if the PC is off, WSL has shut down, or Airflow was stopped. Closing the terminal can stop a foreground `airflow standalone`; run it in `tmux` (or with `nohup`) if you want it to survive closing the window. Airflow does not start by itself after a reboot.

## If the PC was off
- `catchup=False`: only the **latest** missed run happens when Airflow starts; older missed runs are skipped.
- Analytics: the re-fetch of the last N days (default 10) closes the gap if the PC was off for up to N days. Longer gap: trigger with a bigger `days`.
- Snapshots: a missed daily snapshot **cannot be recovered**; the Data API only gives today's counts.

## Expired login
The OAuth consent screen in **Testing** mode expires refresh tokens after **7 days**. A failed DAG task prints "LOGIN EXPIRED ... run `yt auth youtube`" (the `yt` command exits with code 2). Fix: `source .venv/bin/activate && yt auth youtube` (add `--manual` if no browser opens; add `--analytics` if the analytics scope is missing), then re-run the failed task. Moving the consent screen to Production removes the 7-day limit.

## Failures
A failed task retries twice (10 minutes apart). After the last failure a row with `status = failed` is written to `ingestion_runs`.

## Backup: export to Parquet
```bash
source .venv/bin/activate
yt export parquet
```
Writes every table (12: refined, staging, `ingestion_runs`, `dq_results`) to `gs://yt-dev-ingestion/exports/dt=YYYY-MM-DD/<table>/part-*.parquet` using free BigQuery extract jobs. It also copies `sql/ddl`, `sql/merges` and `docs` next to the data and writes `manifest.json` **last** (table names, row counts, aggregates, schema, partitioning, export time). A folder without a manifest is an unfinished export and is ignored. An export never overwrites: a second export on the same day goes to `exports/dt=…/run_id=<id>/`. It refuses to run if an `ingestion_runs` row has status `running`, and fails if a table changes while it is exported (run it again). Airflow runs it weekly (`yt_weekly_export`, Sundays 11:00 IST; unpause it in the UI).

Raw API files (`raw/`) are **not** in the exports. Download them now and then:
`gcloud storage cp -r gs://yt-dev-ingestion/raw ~/backups/yt-raw-$(date +%F)`

## Restore
```bash
bq --location=asia-south2 mk --dataset youtube-automation-516912:yt_restore_test   # empty scratch dataset
yt restore parquet --export-date 2026-12-09 --target-dataset yt_restore_test
```
It creates the tables from the export's own DDL (partitioning and clustering come back), loads the Parquet files, then prints manifest vs restored vs live row counts, aggregates (`SUM(views)`, `COUNT(DISTINCT video_id)` for `fact_video_daily`, `SUM(view_count)` for `fact_snapshot`) and partitioning/clustering for those two tables. Exit code 1 on any mismatch. Rules:
- It **refuses** `yt_dev_ingestion` and any dataset with `prod` in its name unless you add `--force`.
- It refuses a table that already has a different number of rows (would duplicate). A table that already has exactly the manifest's count is skipped, so a failed restore can be re-run.
- `--create-dataset` creates a missing dataset in the project region.
- If several exports exist for a date, the latest finished one is used.

Delete the scratch dataset when done (this is yours to run): `bq rm -r -d youtube-automation-516912:yt_restore_test`

## Download an export to your PC
`gcloud storage cp -r gs://yt-dev-ingestion/exports/dt=2026-12-09 ~/backups/`

## Rebuild everything from git + an export
1. `git clone` the repo; create `.venv` (`python -m venv .venv && pip install -e .[dev]`); copy `.env.example` to `.env` and fill it in.
2. Recreate the secrets below. Run `yt doctor`.
3. Create the bucket and dataset (same location, `asia-south2`), and tables with `yt gcp init --env dev --apply`.
4. If the dataset is empty, restore into it: `yt restore parquet --export-date DATE --target-dataset yt_dev_ingestion --force`.
5. Raw files: upload your downloaded `raw/` copy back with `gcloud storage cp -r`. Thumbnails and captions can also be re-fetched with `yt ingest thumbnails` / `yt ingest captions` (captions cost quota).
6. Airflow: `python -m venv .venv-airflow`, install Airflow 3.3.2 with the official constraints file, `source airflow/env.sh`, `airflow db migrate`.

## Not backed up (and how to recreate)
| Item | Recreate |
|---|---|
| `.env` | copy `.env.example`, fill in project, region, bucket, dataset, channel ID |
| `secrets/*client*.json` (OAuth client) | Cloud Console -> APIs & Services -> Credentials -> create/download the Desktop app client |
| `secrets/token.json` | `yt auth youtube --analytics --captions` (add `--manual` if no browser opens) |
| GCP login | `gcloud auth application-default login` |
| `airflow_home/` (run history, DB) | `airflow db migrate`; only run history is lost, DAGs live in git |
| `.venv`, `.venv-airflow` | rebuild as above |
| `raw/` in GCS | not in Parquet exports; download periodically (see above) |
| Old thumbnails | YouTube only returns the current one; earlier versions cannot be recovered |

## Bucket protection
Object versioning is **not available** on `gs://yt-dev-ingestion` because it is a hierarchical-namespace bucket (GCS refuses it). The bucket keeps GCS soft delete (7 days): deleted or overwritten objects can be recovered for 7 days. A 30-day rule for old object versions is set but does nothing without versioning. For longer protection, download `exports/` and `raw/` to your PC regularly.
