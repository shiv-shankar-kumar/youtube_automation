"""Data quality checks. Each check returns (name, table, passed, details)."""
import uuid
from datetime import UTC, datetime

from google.cloud import bigquery, storage

from yt.config import Settings

Result = tuple[str, str, bool, str]


def _scalar(client: bigquery.Client, sql: str) -> int:
    return next(iter(client.query(sql).result()))[0]


def run_checks(client: bigquery.Client, s: Settings, expected_videos: int | None = None) -> list[Result]:
    """M3 checks: counts, duplicate keys, NULL keys, negative counts, future dates."""
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    out: list[Result] = []

    n = _scalar(client, f"SELECT COUNT(*) FROM {d}.dim_video")
    if expected_videos is not None:
        out.append(("row_count_vs_source", "dim_video", n == expected_videos,
                    f"dim_video={n}, source={expected_videos}"))
    dup = _scalar(client, f"SELECT COUNT(*) FROM (SELECT video_id FROM {d}.dim_video "
                          "GROUP BY video_id HAVING COUNT(*) > 1)")
    out.append(("no_duplicate_keys", "dim_video", dup == 0, f"{dup} duplicated video_id"))
    nulls = _scalar(client, f"SELECT COUNT(*) FROM {d}.dim_video "
                            "WHERE video_id IS NULL OR title IS NULL OR published_at IS NULL")
    out.append(("no_null_required", "dim_video", nulls == 0, f"{nulls} rows with NULL key/title/date"))
    future = _scalar(client, f"SELECT COUNT(*) FROM {d}.dim_video WHERE published_at > CURRENT_TIMESTAMP()")
    out.append(("no_future_dates", "dim_video", future == 0, f"{future} future published_at"))
    neg = _scalar(client, f"SELECT COUNT(*) FROM {d}.fact_snapshot "
                          "WHERE view_count < 0 OR like_count < 0 OR comment_count < 0")
    out.append(("no_negative_counts", "fact_snapshot", neg == 0, f"{neg} negative counts"))
    dup_s = _scalar(client, f"SELECT COUNT(*) FROM (SELECT 1 FROM {d}.fact_snapshot "
                            "GROUP BY video_id, captured_at, offset_label HAVING COUNT(*) > 1)")
    out.append(("no_duplicate_keys", "fact_snapshot", dup_s == 0, f"{dup_s} duplicated snapshot keys"))
    return out


def thumbnail_checks(client: bigquery.Client, s: Settings) -> list[Result]:
    """Every video has a thumbnail row, keys are unique, and every gcs_uri exists in GCS."""
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    out: list[Result] = []
    missing = [r[0] for r in client.query(
        f"SELECT v.video_id FROM {d}.dim_video v LEFT JOIN {d}.dim_thumbnail t "
        "USING (video_id) WHERE t.video_id IS NULL").result()]
    out.append(("every_video_has_thumbnail", "dim_thumbnail", not missing,
                f"{len(missing)} video(s) without a row" + (f": {missing[:5]}" if missing else "")))
    dup = _scalar(client, f"SELECT COUNT(*) FROM (SELECT 1 FROM {d}.dim_thumbnail "
                          "GROUP BY video_id, version HAVING COUNT(*) > 1)")
    out.append(("no_duplicate_keys", "dim_thumbnail", dup == 0, f"{dup} duplicated (video_id, version)"))
    uris = [r[0] for r in client.query(f"SELECT gcs_uri FROM {d}.dim_thumbnail").result()]
    prefix = f"gs://{s.gcs_bucket}/"
    existing = {f"{prefix}{b.name}" for b in storage.Client(project=s.gcp_project_id)
                .list_blobs(s.gcs_bucket, prefix="raw/youtube_data/thumbnails/")}
    gone = [u for u in uris if u not in existing]
    out.append(("gcs_uri_exists", "dim_thumbnail", not gone,
                f"{len(gone)} of {len(uris)} gcs_uri missing in GCS"))
    return out


def script_checks(client: bigquery.Client, s: Settings, require_full: bool = True) -> list[Result]:
    """Script rows: coverage, unique keys, text rules, and every gcs_uri exists in GCS.

    require_full=False is for a resumable run that stopped early: coverage then reports
    progress instead of failing (the strict `yt dq run` always requires full coverage).
    """
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    out: list[Result] = []
    missing = [r[0] for r in client.query(
        f"SELECT video_id FROM {d}.dim_video WHERE video_id NOT IN "
        f"(SELECT video_id FROM {d}.script_versions WHERE status IN ('ok', 'unavailable'))").result()]
    out.append(("every_video_has_script", "script_versions", not missing or not require_full,
                f"{len(missing)} video(s) still without an ok/unavailable row"))
    dup = _scalar(client, f"SELECT COUNT(*) FROM (SELECT 1 FROM {d}.script_versions "
                          "GROUP BY video_id, version HAVING COUNT(*) > 1)")
    out.append(("no_duplicate_keys", "script_versions", dup == 0, f"{dup} duplicated (video_id, version)"))
    bad = _scalar(client, f"SELECT COUNT(*) FROM {d}.script_versions WHERE "
                          "(status = 'ok' AND (text IS NULL OR text_sha256 IS NULL OR gcs_uri IS NULL)) OR "
                          "(status != 'ok' AND text IS NOT NULL) OR "
                          "(status = 'unavailable' AND status_reason IS NULL)")
    out.append(("status_rules", "script_versions", bad == 0,
                f"{bad} row(s) break: ok needs text+uri, others no text, unavailable needs a reason"))
    uris = [r[0] for r in client.query(
        f"SELECT gcs_uri FROM {d}.script_versions WHERE gcs_uri IS NOT NULL").result()]
    existing = {f"gs://{s.gcs_bucket}/{b.name}" for b in storage.Client(project=s.gcp_project_id)
                .list_blobs(s.gcs_bucket, prefix="raw/youtube_data/captions/")}
    gone = [u for u in uris if u not in existing]
    out.append(("gcs_uri_exists", "script_versions", not gone,
                f"{len(gone)} of {len(uris)} gcs_uri missing in GCS"))
    return out


def save_results(client: bigquery.Client, s: Settings, run_id: str, results: list[Result]) -> None:
    """Write results to dq_results (DML insert so rows are visible at once)."""
    now = datetime.now(UTC).isoformat()
    rows = [{"run_id": run_id, "check_name": n, "table_name": t, "passed": p, "details": d,
             "checked_at": now} for n, t, p, d in results]
    client.load_table_from_json(rows, f"{s.gcp_project_id}.{s.bq_dataset}.dq_results").result()


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]
