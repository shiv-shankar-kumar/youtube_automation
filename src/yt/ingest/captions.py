"""`yt ingest captions`: caption tracks -> raw GCS file + script_versions (resumable).

Resume rule: a video is skipped once it has a script row with status 'ok' or 'unavailable'.
Videos with only 'error' rows (or none) are tried again. The job stops cleanly when its
quota budget is used up, so it can be re-run on the next day.
"""
import hashlib
import html
import json
import logging
import re
import uuid
from datetime import UTC, datetime

import typer
from google.api_core.exceptions import PreconditionFailed
from google.cloud import bigquery, storage
from googleapiclient.errors import HttpError

from yt.config import Settings
from yt.gcp import bigquery as bq
from yt.ingest import raw
from yt.ingest.load import MERGE_DIR
from yt.quality import checks
from yt.youtube import auth, captions, data_api

log = logging.getLogger(__name__)
TIMESTAMP = re.compile(r"\d{2}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[,.]\d{3}")
MARKUP = re.compile(r"<[^>]+>|\{\\an?\d+\}")  # <i>, <font ...>, {\an8}


def normalise_srt(data: bytes) -> str:
    """Spoken text only: drop cue numbers, timestamps and markup. Words are never changed."""
    parts = []
    for block in re.split(r"\n\s*\n", data.decode("utf-8-sig", errors="replace")):
        lines = block.strip().splitlines()
        for i, line in enumerate(lines):
            if TIMESTAMP.search(line):  # text starts after the timestamp line
                parts += lines[i + 1:]
                break
    text = html.unescape(MARKUP.sub("", " ".join(parts)))
    return re.sub(r"\s+", " ", text).strip()


def store_caption(bucket: storage.Bucket, video_id: str, track_id: str, data: bytes) -> str:
    """Save the file exactly as returned. Never overwrite: on a name clash, add a hash."""
    sha = hashlib.sha256(data).hexdigest()
    for name in (f"{track_id}.srt", f"{track_id}.{sha[:12]}.srt"):
        path = f"raw/youtube_data/captions/{video_id}/{name}"
        try:
            bucket.blob(path).upload_from_string(data, content_type="text/plain",
                                                 if_generation_match=0)
            return f"gs://{bucket.name}/{path}"
        except PreconditionFailed:
            if bucket.blob(path).download_as_bytes() == data:
                return f"gs://{bucket.name}/{path}"  # same bytes already stored
    raise RuntimeError("could not store caption file")  # pragma: no cover


def todo_videos(client: bigquery.Client, s: Settings, privacy: str | None = None) -> list[dict]:
    """Videos still needing a script row, newest first. Optionally one privacy_status only."""
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    sql = (f"SELECT v.video_id, v.privacy_status FROM {d}.dim_video v WHERE v.video_id NOT IN "
           f"(SELECT video_id FROM {d}.script_versions WHERE status IN ('ok', 'unavailable')) "
           "AND (@privacy IS NULL OR v.privacy_status = @privacy) ORDER BY v.published_at DESC")
    cfg = bigquery.QueryJobConfig(
        query_parameters=[bigquery.ScalarQueryParameter("privacy", "STRING", privacy)])
    return [dict(r) for r in client.query(sql, job_config=cfg).result()]


def merge_rows(client: bigquery.Client, s: Settings, run_id: str, rows: list[dict]) -> int:
    sql = (MERGE_DIR / "script_versions.sql").read_text().replace(
        "{{dataset}}", f"{s.gcp_project_id}.{s.bq_dataset}")
    params = [bigquery.ScalarQueryParameter("rows", "STRING", json.dumps(rows)),
              bigquery.ScalarQueryParameter("run_id", "STRING", run_id)]
    job = client.query(sql, job_config=bigquery.QueryJobConfig(query_parameters=params))
    job.result()
    return job.num_dml_affected_rows or 0


def _row(video_id: str, status: str, reason: str | None = None, **extra) -> dict:
    return {"video_id": video_id, "status": status, "status_reason": reason,
            "captured_at": datetime.now(UTC).isoformat(), **extra}


def process_video(yt, counter, bucket, s, run_id, started, video_id) -> dict:
    """One video -> one script row. Quota errors propagate so the run can stop cleanly."""
    resp = captions.list_tracks(yt, counter, video_id)
    raw.write_raw_json(s, raw.raw_path("caption_tracks", started, run_id, f"{video_id}.json"), resp)
    items = resp.get("items", [])
    if not items:
        return _row(video_id, "unavailable", "captions.list returned no caption tracks")
    track = captions.choose_track(items)
    if track is None:
        kinds = sorted({f"{i['snippet'].get('trackKind')}/{i['snippet'].get('status')}"
                        for i in items})
        return _row(video_id, "unavailable", f"no downloadable track (found: {', '.join(kinds)})")
    snip, track_id = track["snippet"], track["id"]
    meta = {"caption_track_id": track_id, "caption_language": snip.get("language"),
            "caption_kind": "asr" if snip.get("trackKind", "").lower() == "asr" else "standard"}
    try:
        data = captions.download_track(yt, counter, track_id)
    except HttpError as exc:
        if exc.resp.status in (403, 404):  # permission/not-found: a stable answer, not a glitch
            return _row(video_id, "unavailable", f"download refused: HTTP {exc.resp.status}", **meta)
        raise
    uri = store_caption(bucket, video_id, track_id, data)
    text = normalise_srt(data)
    if not text:
        return _row(video_id, "unavailable", "track downloaded but contains no text",
                    gcs_uri=uri, **meta)
    return _row(video_id, "ok", None, gcs_uri=uri, text=text, word_count=len(text.split()),
                text_sha256=hashlib.sha256(text.encode()).hexdigest(), **meta)


def run_ingest_captions(s: Settings, limit: int | None = None, privacy: str | None = None) -> int:
    """Exit code: 0 ok or stopped cleanly with work left, 1 failures."""
    run_id, started = uuid.uuid4().hex[:12], datetime.now(UTC)
    counter = data_api.ApiCounter(s.max_api_calls_per_run)
    client = bq.get_client(s)
    todo = todo_videos(client, s, privacy)
    typer.echo(f"{len(todo)} {privacy or 'any-privacy'} video(s) still need a script row. Quota budget {s.caption_quota_budget} "
               f"units, up to {captions.COST_PER_VIDEO} per video.")
    rows, written, stop_reason, error = [], 0, None, None
    try:
        yt = data_api.build_client(auth.get_credentials(s, captions=True))
        bucket = storage.Client(project=s.gcp_project_id).bucket(s.gcs_bucket)
        for n, v in enumerate(todo):
            if limit is not None and n >= limit:
                stop_reason = f"--limit {limit} reached"
                break
            if counter.units + captions.COST_PER_VIDEO > s.caption_quota_budget:
                stop_reason = f"quota budget reached ({counter.units}/{s.caption_quota_budget} units)"
                break
            try:
                row = process_video(yt, counter, bucket, s, run_id, started, v["video_id"])
            except captions.QuotaExceeded:
                stop_reason = "YouTube reported the daily quota is exhausted"
                break
            except HttpError as exc:  # transient leftovers: keep going, retry next run
                row = _row(v["video_id"], "error", f"HTTP {exc.resp.status} from API")
            except Exception as exc:  # noqa: BLE001 - one bad video must not stop the others
                row = _row(v["video_id"], "error", f"{type(exc).__name__}: {exc}"[:200])
            rows.append(row)
            typer.echo(f"  {v['video_id']} ({v['privacy_status']}): {row['status']}"
                       + (f" - {row['status_reason']}" if row["status_reason"] else ""))
            if len(rows) % 10 == 0:  # save progress as we go
                written += merge_rows(client, s, run_id, rows[-10:])
        if len(rows) % 10:
            written += merge_rows(client, s, run_id, rows[-(len(rows) % 10):])
    except (auth.AuthError, data_api.BudgetExceeded) as exc:
        stop_reason, error = str(exc), str(exc)
    errors = [r for r in rows if r["status"] == "error"]
    remaining = len(todo) - len(rows) + len(errors)
    results = checks.script_checks(client, s, require_full=remaining == 0 and privacy is None)
    checks.save_results(client, s, run_id, results)
    for name, table, passed, details in results:
        typer.echo(f"[{'PASS' if passed else 'FAIL'}] {table}.{name}: {details}")
    by_status = {st: sum(r["status"] == st for r in rows) for st in ("ok", "unavailable", "error")}
    typer.echo(f"This run: {by_status}; quota units spent {counter.units}; API calls {counter.calls}; "
               f"left to do: {remaining}" + (f"; stopped: {stop_reason}" if stop_reason else ""))
    bad = bool(errors) or not all(r[2] for r in results) or (error is not None)
    status = "failed" if bad else ("partial" if remaining else "success")
    bq.log_run(client, s, "ingest_captions", "resume", status, len(rows), written, counter.calls,
               error or (f"{len(errors)} video(s) errored; will retry" if errors else None),
               run_id=run_id, started_at=started)
    typer.echo(f"Run {run_id}: {status}")
    return 1 if bad else 0
