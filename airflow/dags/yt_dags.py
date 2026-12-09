"""Two daily DAGs. They only call the project's own `yt` commands (project venv), so all
logic stays in the tested Python package and Airflow is just the clock.

Runs on this PC while Airflow is running. If the PC was off, only the latest missed run
happens (catchup=False); see docs/RUNBOOK.md.
"""
import subprocess
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG, Param

REPO = Path(__file__).resolve().parents[2]
YT = f"cd {REPO} && {REPO}/.venv/bin/yt"  # cwd = repo so `yt` reads the repo's .env
IST = pendulum.timezone("Asia/Kolkata")


def record_failure(context) -> None:
    """On a failed task: write a row to ingestion_runs and print a clear message.
    Exit code 2 from `yt` means the YouTube login expired or was revoked."""
    ti = context["ti"]
    reason = str(context.get("exception", ""))
    cmd = [f"{REPO}/.venv/bin/yt", "record-failure", ti.dag_id]
    if "exit code 2" in reason:
        cmd.append("--auth-expired")
    else:
        cmd += ["--message", f"task {ti.task_id}: {reason}"]
    result = subprocess.run(cmd, check=False, cwd=REPO, capture_output=True, text=True, timeout=120)
    print(result.stdout or result.stderr)


default_args = {
    "owner": "yt",
    "retries": 2,
    "retry_delay": timedelta(minutes=10),
    "on_failure_callback": record_failure,
}

with DAG(
    dag_id="yt_daily_ingest",
    schedule="30 9 * * *",  # 09:30 IST
    start_date=pendulum.datetime(2026, 12, 1, tz=IST),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    params={"days": Param(10, type="integer", minimum=1, description="Analytics days to re-fetch")},
    tags=["youtube"],
) as daily_ingest:
    videos = BashOperator(task_id="ingest_videos", bash_command=f"{YT} ingest videos",
                          execution_timeout=timedelta(minutes=30))
    analytics = BashOperator(
        task_id="ingest_analytics_incremental",
        bash_command=f"{YT} ingest analytics --incremental --days {{{{ params.days }}}}",
        execution_timeout=timedelta(hours=2))
    dq = BashOperator(task_id="dq_run", bash_command=f"{YT} dq run",
                      execution_timeout=timedelta(minutes=30))
    videos >> analytics >> dq

with DAG(
    dag_id="yt_snapshots_daily",
    schedule="30 10 * * *",  # 10:30 IST
    start_date=pendulum.datetime(2026, 12, 1, tz=IST),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    params={"dry_run": Param(False, type="boolean", description="Plan only; no API, no writes")},
    tags=["youtube"],
) as snapshots_daily:
    BashOperator(task_id="snapshot_run",
                 bash_command=f"{YT} snapshot run {{{{ '--dry-run' if params.dry_run else '' }}}}",
                 execution_timeout=timedelta(minutes=30))

with DAG(
    dag_id="yt_weekly_export",
    schedule="0 11 * * 0",  # Sundays 11:00 IST
    start_date=pendulum.datetime(2026, 12, 1, tz=IST),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["youtube"],
) as weekly_export:
    BashOperator(task_id="export_parquet", bash_command=f"{YT} export parquet",
                 execution_timeout=timedelta(hours=1))
