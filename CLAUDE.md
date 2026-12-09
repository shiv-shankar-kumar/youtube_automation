# CLAUDE.md: youtube_automation (Psychology Seekers ingestion)

You are building the **ingestion pipeline** for the YouTube channel Psychology Seekers. Nothing else yet.
Read this whole file before writing code. Follow it over your own defaults.

## 1. Goal and scope

**Goal:** a reliable, repeatable extract, transform, load (ETL) job that pulls everything the YouTube APIs give us about each video, stores the untouched raw data in **GCS**, and loads clean tables into **BigQuery**. Later agents will use these tables as the single source of truth.

**In scope**
- Video metadata and current statistics (YouTube Data API).
- Daily performance, traffic sources, audience and retention data (YouTube Analytics API).
- Thumbnail images (downloaded from the URLs the API returns) stored in GCS.
- Scripts, taken from YouTube **caption tracks** (stored as transcript text).
- Snapshots of video stats at fixed time offsets after publication.
- Data quality checks, run logs, and a Parquet export for backup.

**Out of scope (do not build, do not suggest building now)**
- Any LLM call, tagging, embeddings, agents, a master agent or memory.
- Mapping local folders to videos, uploading local scripts or thumbnails, local-versus-YouTube verification. These are postponed. The YouTube `video_id` is the only key for now.
- Thumbnail generation, video production, uploading or publishing to YouTube, dashboards, a web UI.

**Channel facts:** about 20.7K subscribers, 94 videos, last upload about a year ago. The owner is a data engineer and is still building Python code-reading skill, so keep code simple: small functions, clear names, short docstrings, comments that explain why.

## 2. Non-negotiable rules

1. **Git from the first minute.** `git init`, then commit after every working milestone with a clear message. Never leave the repo broken at the end of a milestone. Do not rewrite history.
2. **One milestone at a time.** Finish, test and commit a milestone, summarise it, then **stop** and wait for the owner to say go.
3. **Ask before touching cloud resources.** Before creating, changing or deleting any GCP resource (buckets, datasets, tables, service accounts, schedulers, IAM, secrets), print the exact command or plan and wait for approval. Never delete data or resources unprompted. Default to `dev`. Never touch `prod` unless the owner explicitly says so.
4. **No secrets in git.** API keys, OAuth client files, tokens and `.env` are git-ignored. Provide `.env.example` with placeholders only. Never print secrets in logs or output.
5. **Raw data is immutable.** Save API responses to GCS exactly as received, under a new run-specific path. Never overwrite or edit raw files.
6. **Idempotent loads.** Running any job twice must not create duplicates (use MERGE or deterministic keys).
7. **Never invent data.** If the API does not return something, store NULL (or a status of `unavailable` with the reason). Never estimate metrics or fabricate text.
8. **Read-only toward YouTube.** The code may only read from YouTube. It must never upload, update, delete or publish anything.
9. **Official APIs only.** Do not scrape YouTube pages or use unofficial downloaders.
10. **Keep it simple.** Build only what the current milestone needs. No frameworks or abstractions for the future.
11. **Test before saying done.** Run the tests and `yt doctor`, and show the output.

## 3. Environment

- The owner works in **Ubuntu on WSL2 (bash)**. Repo path: `~/projects/youtube_automation`, on the Linux filesystem. Use POSIX paths and `pathlib`. Never put the repo under `/mnt/c`.
- Python 3.12 is installed. Use `uv` if available (install it if the owner approves); otherwise `python -m venv .venv` and `pip`. Create and manage the virtual environment yourself. Pin dependencies in `pyproject.toml`.
- Already installed: git, gcloud CLI, Claude Code. GCP login is done with Application Default Credentials (`gcloud auth application-default login`).
- The browser is on the Windows side. For OAuth, print the sign-in URL and support both an automatic localhost redirect and a manual copy-and-paste of the code, because WSL does not always open a browser.

**Libraries:** `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `google-cloud-storage`, `google-cloud-bigquery`, `google-cloud-secret-manager`, `pydantic-settings`, `typer`, `pytest`, `ruff`, and `pillow` plus `imagehash` for thumbnail hashes.

## 4. Repository layout

```
youtube_automation/
  CLAUDE.md
  README.md
  pyproject.toml
  .env.example
  .gitignore                # .env, secrets/, data/, .venv, __pycache__
  src/yt/
    cli.py                  # Typer entry point: `yt ...`
    config.py               # settings from environment
    logging_setup.py
    gcp/                    # storage.py, bigquery.py, secrets.py
    youtube/                # auth.py, data_api.py, analytics_api.py, captions.py
    ingest/                 # raw.py, transform.py, load.py, snapshots.py, thumbnails.py
    quality/                # checks.py
  sql/
    ddl/                    # one .sql file per table (source of truth for schemas)
    merges/                 # MERGE statements for refined loads
  tests/
  docs/
    DATA_MODEL.md
    DECISIONS.md            # date, decision, reason
    RUNBOOK.md
  data/                     # local scratch only, git-ignored
```

## 5. Environments and configuration

- Two environments: `dev` and `prod`, with separate BigQuery datasets (`yt_dev_ingestion`, `yt_prod_ingestion`) and separate GCS buckets or prefixes. The `ENV` variable selects them; default `dev`. Bucket and dataset share one location.
- Variables (all listed in `.env.example`): `ENV`, `GCP_PROJECT_ID`, `GCP_REGION`, `GCS_BUCKET`, `BQ_DATASET`, `YOUTUBE_CHANNEL_ID`, `GOOGLE_OAUTH_CLIENT_FILE`, `OAUTH_TOKEN_SECRET_NAME`, `MAX_API_CALLS_PER_RUN`, `LOG_LEVEL`.
- The owner supplies project ID, region and channel ID in `.env`. Never hard-code them.
- Code must run unchanged later as a Cloud Run job: configuration only through environment variables, no hard-coded paths.

## 6. Data layers

**Raw (GCS), immutable**
```
gs://<bucket>/raw/youtube_data/<entity>/dt=YYYY-MM-DD/run_id=<id>/<file>.json
gs://<bucket>/raw/youtube_analytics/<entity>/dt=YYYY-MM-DD/run_id=<id>/<file>.json
gs://<bucket>/raw/youtube_data/captions/<video_id>/<track_id>.<ext>
gs://<bucket>/raw/youtube_data/thumbnails/<video_id>/<sha256>.jpg
```

**Staging (BigQuery):** raw JSON loaded as-is with `run_id` and `ingested_at` (`stg_` prefix).

**Refined (BigQuery):** clean, typed, partitioned or clustered where useful. DDL lives in `sql/ddl/` and is applied by a command, never by hand.

## 7. Refined tables (version 1)

Every table carries `ingested_at` and `source_run_id`. Confirm exact field names against the **current official API documentation**, which you must read; do not rely on memory. Record any API limitation in `docs/DATA_MODEL.md`.

| Table | Grain | Key columns |
|---|---|---|
| `dim_video` | one row per video | video_id (PK), title, description, published_at, duration_s, tags, category_id, privacy_status, current_thumbnail_url |
| `dim_thumbnail` | one row per thumbnail version | video_id, version, gcs_uri (the image file in GCS), sha256, phash, width, height, source_url, captured_at |
| `script_versions` | one row per transcript version | video_id, version, gcs_uri (raw caption file), text (normalised), text_sha256, word_count, caption_track_id, caption_language, caption_kind (`standard` or `asr`), status (`ok`, `unavailable`, `error`), status_reason, captured_at |
| `fact_snapshot` | video per snapshot | video_id, captured_at, offset_label, view_count, like_count, comment_count |
| `fact_video_daily` | video per day | video_id, date, views, estimated_minutes_watched, average_view_duration_s, average_view_percentage, likes, comments, shares, subscribers_gained, subscribers_lost, impressions (nullable), impressions_ctr (nullable) |
| `fact_traffic_source_daily` | video, day, source type | video_id, date, traffic_source_type, views, estimated_minutes_watched |
| `fact_retention_curve` | video, point on curve | video_id, elapsed_video_time_ratio, audience_watch_ratio, relative_retention_performance (nullable), captured_at |
| `fact_audience` | scope and dimension | scope (`channel` or `video`), video_id (nullable), date_range, dimension (`age`, `gender`, `country`, `device`), value, viewer_percentage |
| `ingestion_runs` | one row per job run | run_id, job, mode, started_at, finished_at, status, rows_read, rows_written, api_calls, error |
| `dq_results` | one row per check | run_id, check_name, table_name, passed, details |

Snapshot offset labels: `daily` (used from M6), `adhoc`, `backfill`. The earlier plan of `+1h` … `+30d` labels was dropped (see `docs/DECISIONS.md`, 2026-12-09); elapsed time is derived from `captured_at` and `published_at`.

## 8. API behaviour to respect

- **Data API (v3):** read the channel's uploads playlist, then `videos.list` in batches of up to 50 IDs (snippet, contentDetails, statistics, status). Count calls and stop at `MAX_API_CALLS_PER_RUN`. Respect the daily quota (default about 10,000 units; verify in the docs).
- **Analytics API:** per-video daily metrics, traffic sources, audience and retention. Data arrives with a delay, so short-offset snapshots (+1h to +48h) use Data API counts only; leave impressions and CTR NULL and fill them later. Verify valid metric and dimension combinations in the docs and split calls where they are incompatible. Some old videos may have gaps; store NULL.
- **Thumbnails:** take the highest-resolution URL the Data API returns (maxres, then standard, high, medium). Download the bytes, store in GCS, compute `sha256` and a perceptual hash. A new hash for the same video is a new `version`. YouTube only returns the current thumbnail, so earlier versions cannot be recovered; say so in `docs/DATA_MODEL.md`.
- **Captions (scripts):** use `captions.list` per video, then `captions.download` for the best track. This needs the channel owner's OAuth and the `youtube.force-ssl` scope (verify in the docs). That is the only scope beyond read-only, and the code may call **only** caption list and download with it. Download costs quota (verify the cost): count calls, resume across days. Prefer an uploaded (`standard`) track over an auto-generated (`asr`) one and record which. If no track can be downloaded, write a row with `status = unavailable` and the reason; leave `text` NULL. Store the raw caption file in GCS exactly as returned; the normalised text (timestamps and markup stripped) goes in `text`. Remember that a caption transcript is spoken text, not the original written script.
- **OAuth:** desktop-app flow for the channel owner. Scopes: YouTube readonly, YouTube Analytics readonly, and `youtube.force-ssl` for captions only. Store the refresh token in Secret Manager in the cloud and in a git-ignored local file during development. Detect an expired or revoked token and print a clear re-authorise message.
- **Reliability:** retry transient errors (429, 5xx) with exponential backoff. Do not retry other 4xx errors.

## 9. Data quality checks (run after every load)

- Row counts against source counts.
- No duplicate primary keys; no NULLs in required key columns.
- Dates not in the future; counts not negative.
- Freshness: the latest snapshot is not older than expected.
- Every video in `dim_video` has a thumbnail row and a script row (`ok`, or `unavailable` with a reason); report any that do not.
- Every `gcs_uri` in `dim_thumbnail` and `script_versions` points to an object that exists.
Results go to `dq_results`. A failure causes a non-zero exit code and is never silently skipped.

## 10. CLI commands (target)

```
yt doctor                       # config, auth, GCP access, tools present
yt gcp init --env dev           # prints a plan; creates resources only after approval
yt auth youtube                 # OAuth flow
yt ingest videos                # Data API -> raw -> staging -> refined (dim_video, fact_snapshot)
yt ingest thumbnails            # current YouTube thumbnails -> GCS + dim_thumbnail
yt ingest captions              # YouTube captions -> GCS + script_versions (resumable)
yt ingest analytics --backfill  # Analytics history for all videos
yt snapshot run                 # take all due snapshots
yt dq run                       # data quality checks
yt export parquet               # export refined tables to GCS as Parquet (backup)
```

## 11. Milestones (strictly one at a time, in this order)

**M1. Foundation.** Repo, `pyproject.toml`, virtual environment, config, logging, `yt doctor`, `.env.example`, `.gitignore`, README with WSL setup steps, first commit. *Done when:* `yt doctor` runs and `pytest` passes.

**M2. GCP init (dev).** DDL files for all tables, `yt gcp init --env dev` (plan first, apply after approval), `ingestion_runs` and `dq_results` working. *Done when:* tables exist in `yt_dev_ingestion` and a dummy run is logged.

**M3. YouTube auth and video ingest.** OAuth, uploads playlist, `videos.list`, raw JSON to GCS, staging, MERGE into `dim_video` and `fact_snapshot` (`adhoc`). *Done when:* all 94 videos are in `dim_video` and quality checks pass.

**M4. Thumbnails and captions.** `yt ingest thumbnails` and `yt ingest captions` with quota counting and resume. *Done when:* every video has a thumbnail row and a script row (`ok` or `unavailable` with reason), and the owner has opened three thumbnails and three transcripts and confirmed they look right.

**M5. Analytics backfill.** Daily metrics, traffic sources, audience and retention into raw and refined, with NULLs where unavailable. *Done when:* three videos spot-checked against YouTube Studio and the results noted in `docs/DATA_MODEL.md`.

**M6. Snapshots and local scheduling (Airflow).** `yt snapshot run`: one `daily` snapshot per public video published in the last 30 days, per Asia/Kolkata calendar day, Data API counts only. `yt ingest analytics --incremental --days N`. Two Airflow DAGs (`yt_daily_ingest`, `yt_snapshots_daily`) running locally in a separate `.venv-airflow`; `docs/RUNBOOK.md` for operation. **No cloud changes in M6** (no Cloud Run, Scheduler, Secret Manager, IAM, Dockerfile): the owner wants zero new cost. *Done when:* both DAGs appear in Airflow, `airflow dags test` passes for each against dev, snapshot unit tests pass, and the snapshot logic is shown with `--dry-run --as-of`.

**M7. Backup and restore.** `yt export parquet`, GCS object versioning (after approval), a documented restore procedure in `docs/RUNBOOK.md`. *Done when:* a test restore from Parquet into a scratch dataset works.

## 12. Working style

- Start each milestone with the plan in a few lines. Then build, test, show results, commit and stop.
- If this file conflicts with the API docs or reality, say so and propose a fix instead of working around it silently.
- If you need something only the owner has (IDs, console steps, decisions), ask once, clearly, and list exact steps for any manual console work (for example creating the OAuth client).
- Keep `docs/DECISIONS.md` current: date, decision, reason.
- Explain anything non-obvious in plain language when you summarise a milestone.