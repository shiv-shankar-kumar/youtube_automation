"""`yt ingest videos`: the whole M3 flow in one small function."""
import logging
import uuid
from datetime import UTC, datetime

import typer

from yt.config import Settings
from yt.gcp import bigquery as bq
from yt.ingest import load, raw
from yt.quality import checks
from yt.youtube import auth, data_api

log = logging.getLogger(__name__)


def run_ingest_videos(s: Settings) -> int:
    """Returns a process exit code: 0 ok, 1 failed."""
    run_id, started = uuid.uuid4().hex[:12], datetime.now(UTC)
    counter = data_api.ApiCounter(s.max_api_calls_per_run)
    client = bq.get_client(s)
    rows_read = rows_written = 0
    try:
        yt = data_api.build_client(auth.get_credentials(s))
        playlist = data_api.get_uploads_playlist_id(yt, counter, s.youtube_channel_id)
        ids = data_api.list_video_ids(yt, counter, playlist)
        items = data_api.fetch_videos(yt, counter, ids)
        rows_read = len(items)
        typer.echo(f"Playlist lists {len(ids)} videos; videos.list returned {len(items)}.")
        # 1) raw first, exactly as received
        uri = raw.write_raw_json(s, raw.raw_path("videos", started, run_id, "videos.json"), items)
        # 2) staging, 3) refined
        load.load_staging(client, s, run_id, started, items)
        load.run_merge(client, s, "dim_video", run_id)
        load.run_merge(client, s, "fact_snapshot", run_id, captured_at=started, offset_label="adhoc")
        rows_written = len(items)
        results = checks.run_checks(client, s, expected_videos=len(ids))
        checks.save_results(client, s, run_id, results)
        failed = [r for r in results if not r[2]]
        for name, table, passed, details in results:
            typer.echo(f"[{'PASS' if passed else 'FAIL'}] {table}.{name}: {details}")
        status = "failed" if failed else "success"
        bq.log_run(client, s, "ingest_videos", "adhoc", status, rows_read, rows_written,
                   counter.calls, f"{len(failed)} dq check(s) failed" if failed else None,
                   run_id=run_id, started_at=started)
        typer.echo(f"Run {run_id}: {status}; API calls {counter.calls}; raw at {uri}")
        return 1 if failed else 0
    except (auth.AuthError, data_api.BudgetExceeded, ValueError) as exc:
        typer.echo(f"Stopped: {exc}")
        error = str(exc)
        code = auth.EXIT_AUTH if isinstance(exc, auth.AuthError) else 1
    except Exception as exc:
        log.exception("ingest failed")
        error = f"{type(exc).__name__}: {exc}"[:500]
        code = 1
    bq.log_run(client, s, "ingest_videos", "adhoc", "failed", rows_read, rows_written,
               counter.calls, error, run_id=run_id, started_at=started)
    return code
