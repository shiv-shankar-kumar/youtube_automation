"""BigQuery helpers: read DDL files, show a plan, create tables, log runs.

We never create or change the dataset itself: it must already exist.
"""
import uuid
from datetime import UTC, datetime
from pathlib import Path

from google.cloud import bigquery

from yt.config import Settings

DDL_DIR = Path(__file__).resolve().parents[3] / "sql" / "ddl"


def load_ddl(s: Settings) -> dict[str, str]:
    """Return {table_name: DDL text} with the dataset name filled in."""
    full_dataset = f"{s.gcp_project_id}.{s.bq_dataset}"
    return {p.stem: p.read_text().replace("{{dataset}}", full_dataset)
            for p in sorted(DDL_DIR.glob("*.sql"))}


def get_client(s: Settings) -> bigquery.Client:
    return bigquery.Client(project=s.gcp_project_id, location=s.gcp_region)


def existing_tables(client: bigquery.Client, s: Settings) -> set[str]:
    """Tables already in the dataset. Raises NotFound if the dataset is missing."""
    return {t.table_id for t in client.list_tables(f"{s.gcp_project_id}.{s.bq_dataset}")}


def create_tables(client: bigquery.Client, ddl: dict[str, str], skip: set[str]) -> list[str]:
    """Run each DDL that is not already present. Returns the tables created."""
    created = []
    for name, sql in ddl.items():
        if name in skip:
            continue
        client.query(sql).result()
        created.append(name)
    return created


def log_run(client: bigquery.Client, s: Settings, job: str, mode: str, status: str,
            rows_read: int = 0, rows_written: int = 0, api_calls: int = 0,
            error: str | None = None, run_id: str | None = None,
            started_at: datetime | None = None) -> str:
    """Write one row to ingestion_runs and return its run_id.

    Uses an INSERT query (not streaming) so the row is visible immediately.
    """
    run_id = run_id or uuid.uuid4().hex[:12]
    now = datetime.now(UTC)
    started = started_at or now
    sql = f"""
        INSERT INTO `{s.gcp_project_id}.{s.bq_dataset}.ingestion_runs`
        (run_id, job, mode, started_at, finished_at, status, rows_read, rows_written, api_calls, error)
        VALUES (@run_id, @job, @mode, @started, @t, @status, @rr, @rw, @api, @error)
    """
    params = [
        bigquery.ScalarQueryParameter("run_id", "STRING", run_id),
        bigquery.ScalarQueryParameter("job", "STRING", job),
        bigquery.ScalarQueryParameter("mode", "STRING", mode),
        bigquery.ScalarQueryParameter("started", "TIMESTAMP", started),
        bigquery.ScalarQueryParameter("t", "TIMESTAMP", now),
        bigquery.ScalarQueryParameter("status", "STRING", status),
        bigquery.ScalarQueryParameter("rr", "INT64", rows_read),
        bigquery.ScalarQueryParameter("rw", "INT64", rows_written),
        bigquery.ScalarQueryParameter("api", "INT64", api_calls),
        bigquery.ScalarQueryParameter("error", "STRING", error),
    ]
    client.query(sql, job_config=bigquery.QueryJobConfig(query_parameters=params)).result()
    return run_id
