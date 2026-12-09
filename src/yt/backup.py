"""Backup and restore: BigQuery tables <-> Parquet files in GCS.

Export never overwrites: every export folder is written once, and manifest.json is written
last, so a folder without a manifest is an unfinished export and is never used for restore.
"""
import json
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from google.api_core.exceptions import InternalServerError, NotFound, ServiceUnavailable
from google.cloud import bigquery, storage

from yt.config import Settings
from yt.gcp import bigquery as bq

log = logging.getLogger(__name__)
REPO = Path(__file__).resolve().parents[2]
IST = ZoneInfo("Asia/Kolkata")
SOURCE_DATASET = "yt_dev_ingestion"
# Extra checks beyond row counts: a restore that loses a column's values would still
# match counts, so we also compare a few aggregates and the table layout.
AGGREGATES = {
    "fact_video_daily": {"sum_views": "SUM(views)", "distinct_videos": "COUNT(DISTINCT video_id)"},
    "fact_snapshot": {"sum_view_count": "SUM(view_count)"},
}
LAYOUT_TABLES = ["fact_video_daily", "fact_snapshot"]  # partitioning + clustering compared


class BackupError(Exception):
    """A refusal or failure with a message that is safe to print."""


# ---------- small pure helpers (unit tested) ----------

def export_prefix(day: str, taken: bool, run_id: str) -> str:
    """Folder for an export. The first one of a day is exports/dt=DAY/; a second one the
    same day goes to a run_id sub-folder so nothing is ever overwritten."""
    base = f"exports/dt={day}/"
    return f"{base}run_id={run_id}/" if taken else base


def check_restore_target(target: str, force: bool, source_dataset: str = SOURCE_DATASET) -> None:
    """Refuse to restore into the live dev dataset or any prod dataset without --force."""
    if not force and (target in (source_dataset, SOURCE_DATASET) or "prod" in target.lower()):
        raise BackupError(f"Refusing to restore into '{target}' (live dev or prod dataset). "
                          "Use a scratch dataset, or pass --force if you really mean it.")


def pick_latest(manifests: list[tuple[str, dict]]) -> tuple[str, dict]:
    """From [(prefix, manifest)], the most recent export (by exported_at)."""
    if not manifests:
        raise BackupError("No finished export (manifest.json) found for that date.")
    return max(manifests, key=lambda m: m[1]["exported_at"])


def compare(restored, expected) -> bool:
    return restored == expected


# ---------- export ----------

def running_jobs(client: bigquery.Client, s: Settings) -> int:
    """Rows in ingestion_runs whose status is 'running' (an export during a load is unsafe)."""
    sql = f"SELECT COUNT(*) FROM `{s.gcp_project_id}.{s.bq_dataset}.ingestion_runs` WHERE status = 'running'"
    return next(iter(client.query(sql).result()))[0]


def table_facts(client: bigquery.Client, s: Settings, table: str) -> dict:
    """Row count, aggregates, schema and layout of one table, read right now."""
    full = f"{s.gcp_project_id}.{s.bq_dataset}.{table}"
    parts = ["COUNT(*) AS row_count"] + [f"{expr} AS {name}" for name, expr in AGGREGATES.get(table, {}).items()]
    row = dict(next(iter(client.query(f"SELECT {', '.join(parts)} FROM `{full}`").result())))
    meta = client.get_table(full)
    return {
        "row_count": row.pop("row_count"),
        "aggregates": row,
        "schema": [{"name": f.name, "type": f.field_type, "mode": f.mode} for f in meta.schema],
        "partitioning": meta.time_partitioning.field if meta.time_partitioning else None,
        "clustering": list(meta.clustering_fields or []),
    }


def extract_with_retry(client, source: str, uri: str, cfg, tries: int = 3) -> None:
    """BigQuery sometimes answers 500/503 for a healthy extract; retry with a growing pause.
    Re-running an extract is safe: the files for this table are only complete once it succeeds,
    and the manifest is written last."""
    for attempt in range(1, tries + 1):
        try:
            client.extract_table(source, uri, job_config=cfg).result()
            return
        except (InternalServerError, ServiceUnavailable):
            if attempt == tries:
                raise
            time.sleep(10 * attempt)


def upload_new(bucket, path: str, local: Path | None = None, text: str | None = None) -> None:
    """Upload one file; if_generation_match=0 makes GCS refuse to replace an existing object."""
    blob = bucket.blob(path)
    if local is not None:
        blob.upload_from_filename(str(local), if_generation_match=0)
    else:
        blob.upload_from_string(text, content_type="application/json", if_generation_match=0)


def run_export(s: Settings) -> dict:
    """Export every table in the dataset to Parquet. Returns the manifest."""
    client = bq.get_client(s)
    if (n := running_jobs(client, s)):
        raise BackupError(f"Refusing to export: {n} ingestion_runs row(s) have status 'running'.")
    run_id, started = uuid.uuid4().hex[:12], datetime.now(UTC)
    bucket = storage.Client(project=s.gcp_project_id).bucket(s.gcs_bucket)
    day = started.astimezone(IST).strftime("%Y-%m-%d")
    taken = any(True for _ in bucket.list_blobs(prefix=f"exports/dt={day}/", max_results=1))
    prefix = export_prefix(day, taken, run_id)
    tables = sorted(t.table_id for t in client.list_tables(f"{s.gcp_project_id}.{s.bq_dataset}"))
    manifest = {"export_id": run_id, "exported_at": started.isoformat(), "project": s.gcp_project_id,
                "dataset": s.bq_dataset, "bucket": s.gcs_bucket, "prefix": prefix, "tables": {}}
    for table in tables:
        before = table_facts(client, s, table)
        uri = f"gs://{s.gcs_bucket}/{prefix}{table}/part-*.parquet"
        cfg = bigquery.ExtractJobConfig(destination_format="PARQUET", compression="SNAPPY")
        extract_with_retry(client, f"{s.gcp_project_id}.{s.bq_dataset}.{table}", uri, cfg)
        after = table_facts(client, s, table)
        if after["row_count"] != before["row_count"] or after["aggregates"] != before["aggregates"]:
            raise BackupError(f"{table} changed while it was being exported. Run the export again "
                              "when no job is writing. (No manifest was written; this folder is unusable.)")
        manifest["tables"][table] = before
        log.info("exported %s: %s rows", table, before["row_count"])
    for folder, pattern in (("ddl", "sql/ddl/*.sql"), ("merges", "sql/merges/*.sql"), ("docs", "docs/*.md")):
        for f in sorted(REPO.glob(pattern)):
            upload_new(bucket, f"{prefix}{folder}/{f.name}", local=f)
    upload_new(bucket, f"{prefix}manifest.json", text=json.dumps(manifest, indent=2, default=str))
    bq.log_run(client, s, "export_parquet", "full", "success", sum(t["row_count"] for t in manifest["tables"].values()),
               len(tables), 0, None, run_id=run_id, started_at=started)
    return manifest


# ---------- restore ----------

def find_export(s: Settings, export_date: str) -> tuple[str, dict]:
    """The latest finished export for a date (YYYY-MM-DD): (prefix, manifest)."""
    bucket = storage.Client(project=s.gcp_project_id).bucket(s.gcs_bucket)
    found = [(b.name.removesuffix("manifest.json"), json.loads(b.download_as_text()))
             for b in bucket.list_blobs(prefix=f"exports/dt={export_date}/") if b.name.endswith("/manifest.json")]
    return pick_latest(found)


def run_restore(s: Settings, export_date: str, target: str, force: bool = False,
                create_dataset: bool = False) -> tuple[dict, str]:
    """Create the tables in `target` from the export's DDL and load the Parquet files.
    Returns (manifest, prefix). Verification is a separate step (verify)."""
    check_restore_target(target, force, s.bq_dataset)
    client = bq.get_client(s)
    prefix, manifest = find_export(s, export_date)
    dataset_ref = f"{s.gcp_project_id}.{target}"
    try:
        client.get_dataset(dataset_ref)
    except NotFound:
        if not create_dataset:
            raise BackupError(f"Dataset {target} does not exist. Create it first, or pass --create-dataset.")
        ds = bigquery.Dataset(dataset_ref)
        ds.location = s.gcp_region
        client.create_dataset(ds)
    bucket = storage.Client(project=s.gcp_project_id).bucket(s.gcs_bucket)
    for table, facts in manifest["tables"].items():
        ddl = bucket.blob(f"{prefix}ddl/{table}.sql").download_as_text()
        client.query(ddl.replace("{{dataset}}", dataset_ref)).result()  # IF NOT EXISTS: safe to repeat
        have = next(iter(client.query(f"SELECT COUNT(*) FROM `{dataset_ref}.{table}`").result()))[0]
        if have == facts["row_count"]:
            log.info("%s already has %s rows; skipped (resume)", table, have)
            continue
        if have and not force:
            raise BackupError(f"{target}.{table} has {have} rows but the export has {facts['row_count']}; "
                              "loading would duplicate data. Use an empty dataset.")
        uri = f"gs://{s.gcs_bucket}/{prefix}{table}/part-*.parquet"
        # list inference: Parquet stores ARRAY columns (dim_video.tags) as nested lists
        cfg = bigquery.LoadJobConfig(source_format="PARQUET", write_disposition="WRITE_APPEND",
                                     parquet_options=bigquery.ParquetOptions.from_api_repr(
                                         {"enableListInference": True}))
        client.load_table_from_uri(uri, f"{dataset_ref}.{table}", job_config=cfg).result()
        log.info("restored %s", table)
    return manifest, prefix


def verify(s: Settings, manifest: dict, target: str) -> tuple[list[list[str]], bool]:
    """Compare manifest vs restored vs the live dataset (s.bq_dataset). Returns (rows, ok).
    ok depends on manifest vs restored only; a live-dataset difference is shown as a note,
    because dev may have legitimately changed since the export."""
    client = bq.get_client(s)
    rows, ok = [], True
    for table, exp in manifest["tables"].items():
        restored = table_facts(client, s.model_copy(update={"bq_dataset": target}), table)
        live = table_facts(client, s, table)
        checks = [("rows", exp["row_count"], restored["row_count"], live["row_count"])]
        checks += [(k, v, restored["aggregates"].get(k), live["aggregates"].get(k))
                   for k, v in exp["aggregates"].items()]
        if table in LAYOUT_TABLES:
            checks += [("partitioning", exp["partitioning"], restored["partitioning"], live["partitioning"]),
                       ("clustering", exp["clustering"], restored["clustering"], live["clustering"])]
        for name, m, r, d in checks:
            good = compare(r, m)
            ok &= good
            note = "OK" if good and d == m else ("MISMATCH" if not good else "OK (live dev changed since export)")
            rows.append([table, name, str(m), str(r), str(d), note])
    return rows, ok
