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


def script_checks(client: bigquery.Client, s: Settings) -> list[Result]:
    """Script rows: coverage, unique keys, text rules, and every gcs_uri exists in GCS.
    """
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    out: list[Result] = []
    # Rule: only PUBLIC videos are expected to have a script. A gap is a warning, never a
    # failure: it is a coverage note, not corrupt data (see DECISIONS.md, 2026-12-09).
    missing = [r[0] for r in client.query(
        f"SELECT video_id FROM {d}.dim_video WHERE privacy_status = 'public' AND video_id NOT IN "
        f"(SELECT video_id FROM {d}.script_versions WHERE status IN ('ok', 'unavailable'))").result()]
    out.append(("every_public_video_has_script", "script_versions", True,
                (f"WARN: {len(missing)} public video(s) without a script row: {missing[:5]}"
                 if missing else "all public videos have a script row")))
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


def analytics_checks(client: bigquery.Client, s: Settings) -> list[Result]:
    """Analytics facts: unique keys, no negatives, no future dates, only known public videos."""
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    out: list[Result] = []
    for table, key in (("fact_video_daily", "video_id, date"),
                       ("fact_traffic_source_daily", "video_id, date, traffic_source_type"),
                       ("fact_retention_curve", "video_id, elapsed_video_time_ratio"),
                       ("fact_audience", "scope, date_range, dimension, value")):
        dup = _scalar(client, f"SELECT COUNT(*) FROM (SELECT 1 FROM {d}.{table} "
                              f"GROUP BY {key} HAVING COUNT(*) > 1)")
        out.append(("no_duplicate_keys", table, dup == 0, f"{dup} duplicated ({key})"))
    # `likes` is excluded: the API reports it per day net of removed likes, so -1 is real data.
    neg = _scalar(client, f"SELECT COUNT(*) FROM {d}.fact_video_daily WHERE views < 0 OR comments < 0 "
                          "OR shares < 0 OR estimated_minutes_watched < 0 OR subscribers_gained < 0 "
                          "OR subscribers_lost < 0")
    out.append(("no_negative_counts", "fact_video_daily", neg == 0, f"{neg} negative values (likes excluded)"))
    neg_likes = _scalar(client, f"SELECT COUNT(*) FROM {d}.fact_video_daily WHERE likes < 0")
    out.append(("negative_likes_info", "fact_video_daily", True,
                f"{neg_likes} day(s) with net-negative likes, kept as received"))
    fut = _scalar(client, f"SELECT COUNT(*) FROM {d}.fact_video_daily WHERE date > CURRENT_DATE()")
    out.append(("no_future_dates", "fact_video_daily", fut == 0, f"{fut} future dates"))
    for table in ("fact_video_daily", "fact_traffic_source_daily", "fact_retention_curve"):
        orphan = _scalar(client, f"SELECT COUNT(*) FROM {d}.{table} WHERE video_id NOT IN "
                                 f"(SELECT video_id FROM {d}.dim_video)")
        out.append(("video_in_dim_video", table, orphan == 0, f"{orphan} rows for unknown videos"))
    cov = next(dict(r) for r in client.query(
        f"SELECT COUNT(*) AS pub, COUNTIF(video_id IN (SELECT video_id FROM {d}.fact_video_daily)) "
        f"AS with_daily FROM {d}.dim_video WHERE privacy_status = 'public'").result())
    out.append(("coverage_info", "fact_video_daily", True,
                f"{cov['with_daily']} of {cov['pub']} public videos have daily rows (gaps stay empty)"))
    return out


def save_results(client: bigquery.Client, s: Settings, run_id: str, results: list[Result]) -> None:
    """Write results to dq_results (DML insert so rows are visible at once)."""
    now = datetime.now(UTC).isoformat()
    rows = [{"run_id": run_id, "check_name": n, "table_name": t, "passed": p, "details": d,
             "checked_at": now} for n, t, p, d in results]
    client.load_table_from_json(rows, f"{s.gcp_project_id}.{s.bq_dataset}.dq_results").result()


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]
