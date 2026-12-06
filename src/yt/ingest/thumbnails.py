"""`yt ingest thumbnails`: download current thumbnails, store in GCS, load dim_thumbnail."""
import hashlib
import io
import json
import logging
import random
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from datetime import UTC, datetime

import imagehash
import typer
from google.api_core.exceptions import PreconditionFailed
from google.cloud import bigquery, storage
from PIL import Image

from yt.config import Settings
from yt.gcp import bigquery as bq
from yt.ingest.load import MERGE_DIR
from yt.quality import checks

log = logging.getLogger(__name__)
RETRY_STATUSES = {429, 500, 502, 503, 504}
EXT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def download(url: str, max_retries: int = 4, sleep=time.sleep) -> bytes:
    """GET the image bytes. Retry 429/5xx with backoff; other errors raise at once."""
    for attempt in range(max_retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUSES or attempt == max_retries:
                raise
            sleep(2**attempt + random.random())
    raise RuntimeError("unreachable")


def describe_image(data: bytes) -> dict:
    """Hashes and size of the image. Raises if the bytes are not a readable image."""
    img = Image.open(io.BytesIO(data))
    img.load()
    return {"sha256": hashlib.sha256(data).hexdigest(), "phash": str(imagehash.phash(img)),
            "width": img.width, "height": img.height, "ext": EXT.get(img.format, "img")}


def store_image(bucket: storage.Bucket, video_id: str, info: dict, data: bytes) -> str:
    """Upload once. If the same object already exists we keep it (never overwrite)."""
    path = f"raw/youtube_data/thumbnails/{video_id}/{info['sha256']}.{info['ext']}"
    try:
        bucket.blob(path).upload_from_string(data, content_type=f"image/{info['ext']}",
                                             if_generation_match=0)
    except PreconditionFailed:
        pass  # identical bytes already stored (same sha256 in the name)
    return f"gs://{bucket.name}/{path}"


def merge_rows(client: bigquery.Client, s: Settings, run_id: str, rows: list[dict]) -> int:
    sql = (MERGE_DIR / "dim_thumbnail.sql").read_text().replace(
        "{{dataset}}", f"{s.gcp_project_id}.{s.bq_dataset}")
    params = [bigquery.ScalarQueryParameter("rows", "STRING", json.dumps(rows)),
              bigquery.ScalarQueryParameter("run_id", "STRING", run_id)]
    job = client.query(sql, job_config=bigquery.QueryJobConfig(query_parameters=params))
    job.result()
    return job.num_dml_affected_rows or 0


def run_ingest_thumbnails(s: Settings) -> int:
    """Returns a process exit code: 0 ok, 1 failed."""
    run_id, started = uuid.uuid4().hex[:12], datetime.now(UTC)
    client = bq.get_client(s)
    d = f"`{s.gcp_project_id}.{s.bq_dataset}`"
    videos = [dict(r) for r in client.query(
        f"SELECT video_id, privacy_status, current_thumbnail_url FROM {d}.dim_video "
        "ORDER BY published_at").result()]
    bucket = storage.Client(project=s.gcp_project_id).bucket(s.gcs_bucket)
    rows, failures = [], []
    by_privacy: Counter = Counter()
    for v in videos:
        vid, url = v["video_id"], v["current_thumbnail_url"]
        try:
            if not url:
                raise ValueError("API returned no thumbnail URL")
            data = download(url)
            info = describe_image(data)
            uri = store_image(bucket, vid, info, data)
            rows.append({"video_id": vid, "gcs_uri": uri, "sha256": info["sha256"],
                         "phash": info["phash"], "width": info["width"],
                         "height": info["height"], "source_url": url,
                         "captured_at": datetime.now(UTC).isoformat()})
            by_privacy[(v["privacy_status"], "ok")] += 1
        except Exception as exc:  # noqa: BLE001 - one bad video must not stop the others
            failures.append(f"{vid} ({v['privacy_status']}): {type(exc).__name__}: {exc}")
            by_privacy[(v["privacy_status"], "failed")] += 1
    written = merge_rows(client, s, run_id, rows) if rows else 0

    typer.echo(f"Videos: {len(videos)}  downloaded: {len(rows)}  new rows: {written}  "
               f"failed: {len(failures)}")
    for (privacy, outcome), n in sorted(by_privacy.items()):
        typer.echo(f"  {privacy:9} {outcome:6} {n}")
    for f in failures:
        typer.echo(f"  FAILED {f}")

    results = checks.thumbnail_checks(client, s)
    checks.save_results(client, s, run_id, results)
    for name, table, passed, details in results:
        typer.echo(f"[{'PASS' if passed else 'FAIL'}] {table}.{name}: {details}")
    bad = bool(failures) or not all(r[2] for r in results)
    bq.log_run(client, s, "ingest_thumbnails", "adhoc", "failed" if bad else "success",
               len(videos), written, 0,
               "; ".join(failures)[:500] if failures else None, run_id=run_id, started_at=started)
    typer.echo(f"Run {run_id}: {'failed' if bad else 'success'}")
    return 1 if bad else 0
