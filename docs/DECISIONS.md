# Decisions

| Date | Decision | Reason |
|---|---|---|
| 2026-12-06 | Use `python -m venv` + pip instead of uv | uv is not installed; CLAUDE.md allows the fallback |
| 2026-12-06 | Renamed `claude.md` to `CLAUDE.md` | Matches the repo layout and the name Claude Code looks for |
| 2026-12-06 | `yt doctor` treats ADC login and OAuth client file as warnings in M1 | They are only needed from M2/M3 |
| 2026-12-06 | Real project/bucket values and OAuth client file live only in git-ignored `.env` and `secrets/`; `.env.example` stays placeholders | A real client secret had been pasted into `.env.example`; rule 4 forbids secrets in git |
| 2026-12-06 | Dev dataset is `yt_dev_ingestion` (already exists, asia-south2, not created by us); prod will be `yt_prod_ingestion` | Owner decision; overrides the `yt_dev`/`yt_prod` names in CLAUDE.md |
| 2026-12-06 | `dim_video` keeps all videos the uploads playlist returns, including private and unlisted (`privacy_status` records which) | Never drop data; consumers can filter. Channel has 94 public + 5 unlisted + 3 private = 102 |
| 2026-12-06 | M3 token stored in local git-ignored `secrets/token.json` only; no Secret Manager yet | Not approved/needed until the Cloud Run job (M6) |
| 2026-12-06 | `fact_snapshot` key is (video_id, captured_at, offset_label); captured_at is fixed per run | Re-merging the same run cannot duplicate; a new run is a legitimately new snapshot |
| 2026-12-06 | Thumbnails are downloaded from the URL stored in `dim_video.current_thumbnail_url` (API-returned, maxres first) with plain HTTPS GET, no API quota | CLAUDE.md section 8: URL comes from the official API; image host is not quota-metered |
| 2026-12-06 | A failed thumbnail download writes no `dim_thumbnail` row and fails the run; the DQ check lists the video | Never invent data; no status column exists on this table |
| 2026-12-06 | `dim_thumbnail` MERGE key is (video_id, sha256); version = max version for the video + 1 | Re-runs are no-ops; a changed image becomes the next version |
| 2026-12-07 | Captions run on a per-run quota budget (`CAPTION_QUOTA_BUDGET`, default 9000) with 250 units reserved per video | Official docs: captions.list 50 + captions.download 200 units; default daily quota 10,000 shared by the project |
| 2026-12-07 | Captions are requested with `tfmt=srt` and stored as `.srt`, never overwritten (hash suffix on a name clash) | Predictable parseable format; the API's default format varies by track |
| 2026-12-07 | `[music]`-style cues from ASR tracks are kept in `text`; only timestamps and markup are stripped | Never edit the words; downstream consumers can filter cues |
| 2026-12-07 | Resume rule: skip videos whose script row is `ok` or `unavailable`; retry `error` | Makes the multi-day job restartable without repeating paid calls |
| 2026-12-07 | The captions scope (`youtube.force-ssl`) is requested only via `yt auth youtube --captions` and only `youtube/captions.py` uses it | CLAUDE.md: that scope may be used only for caption list and download |
| 2026-12-07 | `yt ingest captions --privacy public` limits a run to one privacy_status; the strict full-coverage check is relaxed while a filter is active | Owner chose to caption the 94 public videos first and leave the 8 non-public for later |
| 2026-12-07 | Analytics scope `yt-analytics.readonly` added via `yt auth youtube --analytics`; sign-in keeps scopes already granted | Needed for reports.query; a single token file means scopes only ever grow |
| 2026-12-07 | M5 per-video reports cover public videos only; channel audience is channel-level only | Owner decision |
| 2026-12-07 | Country/device audience: try `viewerPercentage`, fall back to `views`; `viewer_percentage` stays NULL when the metric is not viewerPercentage | Owner chose option (a): never invent a metric; real values stay in `stg_youtube_analytics` |
| 2026-12-07 | `fact_video_daily.likes` may be negative and is kept as received; the "no negative counts" check excludes likes and reports negative-like days as info | Real data: 60 of 1,780 rows are -1 (looks like net likes on days a like was removed; not confirmed in the docs). CLAUDE.md's "counts not negative" does not fit this metric |
| 2026-12-07 | `MAX_API_CALLS_PER_RUN` raised to 400 in local `.env` for the analytics backfill | About 290 calls needed; Analytics requests cost 1 unit each |
| 2026-12-07 | If `reports.query` answers HTTP 500 for a video's full date range, fetch it year by year; a video is only marked fetched if every chunk succeeds | Two videos (`JLRsziO4NZY`, `cM1YKc9W7tE`) 500'd on the lifetime range but worked in smaller windows; real data, nothing estimated |
| 2026-12-09 | M6 uses local Airflow 3.3.2 instead of Dockerfile + Cloud Run + Cloud Scheduler; no cloud changes in M6 | Owner wants zero new cost. Local Airflow is free; Cloud Run/Scheduler/Secret Manager would add resources to manage |
| 2026-12-09 | Airflow lives in its own `.venv-airflow` with the official 3.3.2 constraints file for Python 3.12; `airflow_home/` is git-ignored; UI bound to 127.0.0.1; timezone Asia/Kolkata; example DAGs off | Airflow pins many dependencies that would clash with the project venv; localhost-only keeps the UI private |
| 2026-12-09 | Snapshots are `daily` only (no +1h/+6h labels): one per public video published within 30 days (day 30 in, day 31 out), keyed on video_id + Asia/Kolkata calendar day | The job runs once a day on a PC; short offsets cannot be met. Elapsed time is derived from `captured_at` and `published_at`, so no schema change |
| 2026-12-09 | `yt snapshot run --as-of` is allowed only with `--dry-run` | A real snapshot with a back-dated time would pair today's counts with a past time, i.e. invented history |
| 2026-12-09 | Added `yt ingest analytics --incremental --days N` (default 10): re-fetches daily and traffic reports for the last N days; skips retention curve and channel audience | The MERGEs overwrite those days, so reruns are safe and the re-fetch also covers late corrections and PC downtime up to N days. Retention and audience are lifetime snapshots, not daily data |
| 2026-12-09 | Script coverage check is now rule-based: only PUBLIC videos are expected to have a script, and a gap is a WARN (check passes), not a failure. Renamed `every_public_video_has_script` | The 8 non-public videos were deliberately not captioned, which kept `yt dq run` failing and would turn the daily DAG red. Real data problems (duplicate keys, bad status rules, missing GCS files) still fail |
| 2026-12-09 | `yt` exits with code 2 when the YouTube login is expired or revoked; the DAG failure callback then prints the re-authorise message and writes a failed row to `ingestion_runs` | Makes the most likely failure easy to spot and fix |
| 2026-12-09 | Captions are not scheduled | Costs 250 quota units per video and the scripts rarely change |
| 2026-12-09 | A token refresh now updates only `token` and `expiry` in `secrets/token.json` (`save_refreshed`) | Bug found while testing the DAG: a refresh by a readonly job rewrote the file with only the readonly scope and dropped the analytics scope. The local scope list was restored by hand; the refresh token was never touched |
| 2026-12-09 | Parquet exports go to `exports/dt=DAY/` (second same-day export to `run_id=<id>/` sub-folder), manifest.json written last; raw/ is not exported | Never overwrite; a folder without a manifest is unfinished. Raw is large and already immutable, so it is downloaded separately |
| 2026-12-09 | `yt export parquet` refuses to run if an `ingestion_runs` row has status `running`, and fails if a table changes during the export | Owner request; a consistent backup. Note: no current job writes a `running` row (they log once at the end), so this guard is dormant until one does |
| 2026-12-09 | `yt restore parquet` refuses `yt_dev_ingestion` and any `prod` dataset without `--force`; a table already holding exactly the manifest's row count is skipped, a different non-empty count is refused | Prevents overwriting live data and duplicate loads; makes a failed restore re-runnable without deleting anything |
| 2026-12-09 | Restore verification compares manifest, restored and live dataset: row counts, SUM(views), COUNT(DISTINCT video_id), SUM(view_count), and partitioning/clustering of `fact_video_daily` and `fact_snapshot` | Owner request; matching counts alone would not catch lost values or a changed table layout |
| 2026-12-09 | Object versioning NOT enabled: GCS rejects it on hierarchical-namespace buckets. Relying on 7-day soft delete + downloaded copies. A 30-day non-current-version lifecycle rule was applied (approved) but has no effect | Owner approved the command; it failed with HTTP 400. Alternatives (a second non-HNS backup bucket) need an owner decision |

## 2026-12-08 — M4 step B, captions day 3
Run bfca32389e52: 19 ok, 0 unavailable, 0 error, 4,750 units. All 94 public videos now have a script row (93 rows: 92 ok, 1 unavailable). The 8 non-public videos are deliberately not captioned, awaiting the owner's decision (~2,000 units).

## 2026-12-08 — Captions for the 8 non-public videos skipped
Owner decision: no captions for the 8 non-public videos (saves ~2,000 units). They stay without a script_versions row, so the `every_video_has_script` check will keep listing them; it is informational for these 8.
