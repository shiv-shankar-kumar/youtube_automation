"""`yt ingest analytics --backfill`: Analytics API -> raw GCS -> staging -> refined facts.

Scope (owner decision): per-video reports for PUBLIC videos only, plus channel-level audience.
Resumable: a (report, video) already in staging is skipped. Stops cleanly at the call limit.
"""
import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta

import typer
from googleapiclient.errors import HttpError

from yt.config import Settings
from yt.gcp import bigquery as bq
from yt.ingest import load, raw
from yt.quality import checks
from yt.youtube import analytics_api as api
from yt.youtube import auth, data_api

log = logging.getLogger(__name__)
FLUSH_EVERY = 10  # videos between saves to BigQuery
AUDIENCE_DIMENSIONS = [("age", "ageGroup"), ("gender", "gender"),
                       ("country", "country"), ("device", "deviceType")]
MERGES = ["fact_video_daily", "fact_traffic_source_daily", "fact_retention_curve", "fact_audience"]


def video_reports(video_id: str, start: str, end: str) -> list[tuple[str, dict]]:
    """The three per-video reports: (report_type, query params)."""
    base = {"startDate": start, "endDate": end, "filters": f"video=={video_id}"}
    return [
        ("video_daily", {**base, "dimensions": "day", "metrics": api.DAILY_METRICS, "sort": "day"}),
        ("traffic_daily", {**base, "dimensions": "day,insightTrafficSourceType",
                           "metrics": api.TRAFFIC_METRICS, "sort": "day"}),
        ("retention", {**base, "dimensions": "elapsedVideoTimeRatio",
                       "metrics": api.RETENTION_METRICS}),
    ]


def year_chunks(start: str, end: str) -> list[tuple[str, str]]:
    """Split a date range at calendar-year boundaries: [(start, end), ...]."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    chunks = []
    while first <= last:
        stop = min(date(first.year, 12, 31), last)
        chunks.append((str(first), str(stop)))
        first = stop + timedelta(days=1)
    return chunks


def public_videos(client, s: Settings) -> list[dict]:
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    return [dict(r) for r in client.query(
        f"SELECT video_id, DATE(published_at) AS published FROM {d}.dim_video "
        "WHERE privacy_status = 'public' ORDER BY published_at").result()]


def already_staged(client, s: Settings) -> set[tuple]:
    """(report_type, video_id, range_label) combinations fetched by an earlier run."""
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    return {(r[0], r[1], r[2]) for r in client.query(
        f"SELECT DISTINCT report_type, video_id, range_label FROM {d}.stg_youtube_analytics").result()}


class Run:
    """Holds the state of one run so the helper functions stay small."""

    def __init__(self, s: Settings, client, yt, counter):
        self.s, self.client, self.yt, self.counter = s, client, yt, counter
        self.run_id, self.started = uuid.uuid4().hex[:12], datetime.now(UTC)
        self.pending: list[dict] = []   # staging rows not yet saved
        self.failures: list[str] = []
        self.fetched = {"video_daily": 0, "traffic_daily": 0, "retention": 0, "audience": 0}
        self.empty = 0                  # reports that returned no rows (stored as such)

    def fetch(self, report_type: str, params: dict, video_id: str | None,
              range_label: str | None = None, file_stem: str = "") -> None:
        """Fetch all pages of one report; save raw files; queue staging rows."""
        pages = api.query_pages(self.yt, self.counter, **params)
        for n, page in enumerate(pages, 1):
            raw.write_raw_json(self.s, raw.raw_path(report_type, self.started, self.run_id,
                               f"{file_stem or video_id}_p{n}.json", source="youtube_analytics"), page)
            self.pending.append({"run_id": self.run_id, "ingested_at": self.started.isoformat(),
                                 "report_type": report_type, "video_id": video_id,
                                 "range_label": range_label, "query_json": json.dumps(params),
                                 "response_json": json.dumps(page, ensure_ascii=False)})
        if not any(p.get("rows") for p in pages):
            self.empty += 1

    def fetch_in_year_chunks(self, report_type: str, params: dict, video_id: str) -> None:
        """Fallback when the API answers HTTP 500 for a long date range: ask year by year.
        Rows are queued only if every chunk succeeds, so a half-fetched video is never
        marked as done (and therefore gets retried on the next run)."""
        mark = len(self.pending)
        try:
            for a, b in year_chunks(params["startDate"], params["endDate"]):
                self.fetch(report_type, {**params, "startDate": a, "endDate": b}, video_id,
                           file_stem=f"{video_id}_{a[:4]}")
        except Exception:
            del self.pending[mark:]
            raise

    def flush(self) -> None:
        """Save queued rows to staging, then MERGE this run's rows into the fact tables."""
        if not self.pending:
            return
        table = f"{self.s.gcp_project_id}.{self.s.bq_dataset}.stg_youtube_analytics"
        self.client.load_table_from_json(self.pending, table).result()
        self.pending = []
        for name in MERGES:
            load.run_merge(self.client, self.s, name, self.run_id)


def probe_impressions(run: Run, video_id: str, today: date) -> str:
    """One cheap test: does this API give impressions/CTR? Reports the honest answer."""
    params = {"startDate": str(today - timedelta(days=60)), "endDate": str(today),
              "dimensions": "day", "filters": f"video=={video_id}",
              "metrics": "videoThumbnailImpressions,videoThumbnailImpressionsClickRate"}
    try:
        page = data_api.execute(run.yt.reports().query(ids="channel==MINE", **params), run.counter)
    except HttpError as exc:
        return f"NOT available (HTTP {exc.resp.status}: {exc._get_reason()[:120]})"
    raw.write_raw_json(run.s, raw.raw_path("probe", run.started, run.run_id, "impressions.json",
                                           source="youtube_analytics"), page)
    return f"returned {len(page.get('rows', []))} row(s) - review before loading (not loaded)"


def incremental_start(published: date, today: date, days: int) -> str:
    """First day to re-fetch: N days back, but never before the video existed."""
    return str(max(published, today - timedelta(days=days)))


def run_ingest_analytics(s: Settings, limit: int | None = None,
                         incremental_days: int | None = None) -> int:
    """Exit code: 0 ok or stopped cleanly, 1 failures.

    incremental_days=N re-fetches only the last N days of daily and traffic reports for every
    public video (the MERGEs overwrite those days, so reruns are safe). It skips the retention
    curve and channel audience, which are lifetime snapshots, not daily data."""
    incremental = incremental_days is not None
    counter = data_api.ApiCounter(s.max_api_calls_per_run)
    client = bq.get_client(s)
    run, error, stop_reason, auth_failed = None, None, None, False
    try:
        yt = api.build_client(auth.get_credentials(s, analytics=True))
        run = Run(s, client, yt, counter)
        today = datetime.now(UTC).date()
        videos = public_videos(client, s)
        done = set() if incremental else already_staged(client, s)
        todo = videos if limit is None else videos[:limit]
        typer.echo(f"{len(videos)} public video(s); run {run.run_id}; call limit {s.max_api_calls_per_run}.")
        if not done and videos and not incremental:  # first run only: one unit, answers "are impressions available?"
            typer.echo(f"Impressions/CTR probe: {probe_impressions(run, videos[0]['video_id'], today)}")
        for n, v in enumerate(todo, 1):
            start = (incremental_start(v["published"], today, incremental_days) if incremental
                     else str(min(v["published"], today)))
            for report_type, params in video_reports(v["video_id"], start, str(today)):
                if incremental and report_type == "retention":
                    continue
                if (report_type, v["video_id"], None) in done:
                    continue
                try:
                    try:
                        run.fetch(report_type, params, v["video_id"])
                    except HttpError as exc:
                        if exc.resp.status != 500:
                            raise
                        run.fetch_in_year_chunks(report_type, params, v["video_id"])
                        typer.echo(f"  {report_type} {v['video_id']}: HTTP 500 on full range; "
                                   "fetched year by year")
                    run.fetched[report_type] += 1
                except HttpError as exc:
                    if data_api.is_quota_error(exc):
                        raise
                    run.failures.append(f"{report_type} {v['video_id']}: HTTP {exc.resp.status}")
            if n % FLUSH_EVERY == 0:
                run.flush()
                typer.echo(f"  {n}/{len(todo)} videos done; API calls {counter.calls}")
        if limit is None and not incremental:  # channel audience only on a full backfill
            first = min(v["published"] for v in videos)
            ranges = {"lifetime": (str(first), str(today)),
                      "last_365d": (str(today - timedelta(days=365)), str(today))}
            for label, (start, end) in ranges.items():
                for name, dim in AUDIENCE_DIMENSIONS:
                    if (f"audience_{name}", None, label) in done:
                        continue
                    fetch_audience(run, name, dim, label, start, end)
        run.flush()
    except (auth.AuthError, data_api.BudgetExceeded) as exc:
        stop_reason = str(exc)
        auth_failed = isinstance(exc, auth.AuthError)
        if run:
            run.flush()
    except HttpError as exc:
        if not data_api.is_quota_error(exc):
            error = f"HTTP {exc.resp.status}"
        stop_reason = "Analytics quota exhausted" if data_api.is_quota_error(exc) else error
        if run:
            run.flush()
    if run is None:
        typer.echo(f"Stopped: {stop_reason}")
        return auth.EXIT_AUTH if auth_failed else 1
    results = checks.analytics_checks(client, s)
    checks.save_results(client, s, run.run_id, results)
    for name, table, passed, details in results:
        typer.echo(f"[{'PASS' if passed else 'FAIL'}] {table}.{name}: {details}")
    typer.echo(f"Fetched {run.fetched}; empty reports {run.empty}; failures {len(run.failures)}; "
               f"API calls {counter.calls}" + (f"; stopped: {stop_reason}" if stop_reason else ""))
    for f in run.failures:
        typer.echo(f"  FAILED {f}")
    bad = bool(run.failures) or error is not None or not all(r[2] for r in results) \
        or (stop_reason is not None and "scope" in stop_reason)
    status = "failed" if bad else ("partial" if stop_reason else "success")
    bq.log_run(client, s, "ingest_analytics", "incremental" if incremental else "backfill", status, sum(run.fetched.values()),
               sum(run.fetched.values()), counter.calls,
               (stop_reason or "; ".join(run.failures))[:500] or None,
               run_id=run.run_id, started_at=run.started)
    typer.echo(f"Run {run.run_id}: {status}")
    if bad and auth_failed:
        return auth.EXIT_AUTH
    return 1 if bad else 0


def fetch_audience(run: Run, name: str, dimension: str, label: str, start: str, end: str) -> None:
    """Channel audience for one dimension. Prefer viewerPercentage; if the API refuses it for
    this dimension (country/device), fall back to views and leave viewer_percentage NULL."""
    for metric in ("viewerPercentage", "views"):
        params = {"startDate": start, "endDate": end, "dimensions": dimension, "metrics": metric}
        if dimension in ("country", "deviceType"):
            params["sort"] = f"-{metric}"
        try:
            run.fetch(f"audience_{name}", params, None, range_label=label,
                      file_stem=f"{label}_{name}")
            run.fetched["audience"] += 1
            return
        except HttpError as exc:
            if data_api.is_quota_error(exc):
                raise
            if metric == "views":
                run.failures.append(f"audience_{name} {label}: HTTP {exc.resp.status}")
