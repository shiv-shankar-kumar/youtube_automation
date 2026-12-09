"""`yt snapshot run`: one 'daily' stats snapshot per recent public video per Kolkata day.

Uses Data API counts only (videos.list: 1 unit per 50 videos). A snapshot missed because
the PC was off cannot be recovered later: the API only returns today's counts.
"""
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import typer

from yt.config import Settings
from yt.gcp import bigquery as bq
from yt.ingest import load, raw
from yt.youtube import auth, data_api

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
OFFSET_LABEL = "daily"
WINDOW_DAYS = 30  # a video is snapshotted until it is 30 days old (day 30 yes, day 31 no)


def parse_as_of(text: str) -> datetime:
    """ISO timestamp -> aware datetime. A timestamp without a zone is read as Kolkata time."""
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)


def snapshot_day(moment: datetime) -> date:
    """The Asia/Kolkata calendar day a moment falls on (this is the snapshot key)."""
    return moment.astimezone(IST).date()


def videos_in_window(videos: list[dict], as_of: datetime) -> list[str]:
    """Public videos published at most WINDOW_DAYS full days before as_of (and not after it)."""
    due = []
    for v in videos:
        age = as_of - v["published_at"]
        if v["privacy_status"] == "public" and timedelta(0) <= age and age.days <= WINDOW_DAYS:
            due.append(v["video_id"])
    return due


def plan_snapshots(videos: list[dict], already_today: set[str], as_of: datetime) -> list[str]:
    """Video IDs that still need today's snapshot. Only today is ever planned: a missed
    earlier day is not recoverable, so it is never 'caught up'."""
    return [vid for vid in videos_in_window(videos, as_of) if vid not in already_today]


def load_videos(client, s: Settings) -> list[dict]:
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    return [dict(r) for r in client.query(
        f"SELECT video_id, published_at, privacy_status FROM {d}.dim_video").result()]


def snapshots_taken(client, s: Settings, as_of: datetime) -> set[str]:
    """Videos that already have a daily snapshot on as_of's Kolkata calendar day."""
    from google.cloud import bigquery
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    job = client.query(
        f"SELECT video_id FROM {d}.fact_snapshot WHERE offset_label = @label "
        "AND DATE(captured_at, 'Asia/Kolkata') = @day",
        job_config=bigquery.QueryJobConfig(query_parameters=[
            bigquery.ScalarQueryParameter("label", "STRING", OFFSET_LABEL),
            bigquery.ScalarQueryParameter("day", "DATE", snapshot_day(as_of))]))
    return {r[0] for r in job.result()}


def run_snapshot(s: Settings, dry_run: bool = False, as_of: datetime | None = None) -> int:
    """Exit code: 0 ok, 1 failed. --as-of is only allowed with --dry-run (a back-dated
    snapshot would carry today's counts, which would be invented history)."""
    if as_of is not None and not dry_run:
        typer.echo("--as-of needs --dry-run: a real snapshot always records the real current time.")
        return 1
    run_id, started = uuid.uuid4().hex[:12], datetime.now(UTC)
    now = as_of or started
    counter = data_api.ApiCounter(s.max_api_calls_per_run)
    client = bq.get_client(s)
    rows = 0
    try:
        videos = load_videos(client, s)
        taken = snapshots_taken(client, s, now)
        todo = plan_snapshots(videos, taken, now)
        typer.echo(f"Day {snapshot_day(now)} (Asia/Kolkata): "
                   f"{len(videos_in_window(videos, now))} video(s) in the 30-day window, "
                   f"{len(taken)} already done, {len(todo)} to snapshot.")
        if dry_run:
            for vid in todo:
                typer.echo(f"  would snapshot {vid}")
            typer.echo("Dry run: no API calls, nothing written.")
            return 0
        if todo:
            yt = data_api.build_client(auth.get_credentials(s))
            items = data_api.fetch_videos(yt, counter, todo)
            raw.write_raw_json(s, raw.raw_path("videos", started, run_id, "snapshot_videos.json"), items)
            load.load_staging(client, s, run_id, started, items)
            rows = load.run_merge(client, s, "fact_snapshot_daily", run_id,
                                  captured_at=started, offset_label=OFFSET_LABEL)
        bq.log_run(client, s, "snapshot_run", OFFSET_LABEL, "success", len(todo), rows,
                   counter.calls, None, run_id=run_id, started_at=started)
        typer.echo(f"Run {run_id}: success; {rows} row(s) written; API calls {counter.calls}")
        return 0
    except (auth.AuthError, data_api.BudgetExceeded) as exc:
        typer.echo(f"Stopped: {exc}")
        error = str(exc)
        code = auth.EXIT_AUTH if isinstance(exc, auth.AuthError) else 1
    except Exception as exc:
        log.exception("snapshot run failed")
        error = f"{type(exc).__name__}: {exc}"[:500]
        code = 1
    bq.log_run(client, s, "snapshot_run", OFFSET_LABEL, "failed", 0, rows, counter.calls,
               error, run_id=run_id, started_at=started)
    return code
