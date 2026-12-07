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
