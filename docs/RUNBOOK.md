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
