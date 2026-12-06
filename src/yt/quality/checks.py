"""Data quality checks. Each check returns (name, table, passed, details)."""
import uuid
from datetime import UTC, datetime

from google.cloud import bigquery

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


def save_results(client: bigquery.Client, s: Settings, run_id: str, results: list[Result]) -> None:
    """Write results to dq_results (DML insert so rows are visible at once)."""
    now = datetime.now(UTC).isoformat()
    rows = [{"run_id": run_id, "check_name": n, "table_name": t, "passed": p, "details": d,
             "checked_at": now} for n, t, p, d in results]
    client.load_table_from_json(rows, f"{s.gcp_project_id}.{s.bq_dataset}.dq_results").result()


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]
