"""Load raw video items into staging, then MERGE into refined tables."""
import json
from datetime import datetime

from google.cloud import bigquery

from yt.config import Settings
from yt.gcp.bigquery import DDL_DIR

MERGE_DIR = DDL_DIR.parent / "merges"


def load_staging(client: bigquery.Client, s: Settings, run_id: str, ingested_at: datetime,
                 items: list[dict]) -> int:
    """Append this run's raw items to stg_youtube_videos (raw JSON kept as text)."""
    rows = [{"run_id": run_id, "ingested_at": ingested_at.isoformat(), "video_id": it["id"],
             "raw_json": json.dumps(it, ensure_ascii=False)} for it in items]
    table = f"{s.gcp_project_id}.{s.bq_dataset}.stg_youtube_videos"
    client.load_table_from_json(rows, table).result()
    return len(rows)


def run_merge(client: bigquery.Client, s: Settings, name: str, run_id: str,
              captured_at: datetime | None = None, offset_label: str | None = None) -> int:
    """Run sql/merges/<name>.sql for one run; returns affected row count."""
    sql = (MERGE_DIR / f"{name}.sql").read_text().replace(
        "{{dataset}}", f"{s.gcp_project_id}.{s.bq_dataset}")
    params = [bigquery.ScalarQueryParameter("run_id", "STRING", run_id)]
    if captured_at:
        params.append(bigquery.ScalarQueryParameter("captured_at", "TIMESTAMP", captured_at))
        params.append(bigquery.ScalarQueryParameter("offset_label", "STRING", offset_label))
    job = client.query(sql, job_config=bigquery.QueryJobConfig(query_parameters=params))
    job.result()
    return job.num_dml_affected_rows or 0
