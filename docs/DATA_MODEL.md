# Data model notes

## Source limitations (record here as found)
- **Video count:** the owner's "94 videos" is the *public* count. The uploads playlist returns 102 with the owner's login: 94 public, 5 unlisted, 3 private.
- **Statistics:** `videos.list` returns counts as strings, and any of them can be absent. Absent means NULL, never 0.
- **Thumbnails:** only the *current* thumbnail is available. Earlier versions cannot be recovered. (Used from M4.)
- **Transcripts:** captions are spoken text, not the original written script. (Used from M4.)

## Tables
DDL in `sql/ddl/` is the source of truth; refined loads are MERGEs in `sql/merges/`.
`stg_youtube_videos` holds each raw API item as JSON text per run; `dim_video` and `fact_snapshot` are built from it.

## Thumbnails (M4 step A, run 3e837575d734)
- All 102 videos (94 public, 5 unlisted, 3 private) returned a downloadable thumbnail; all are 1280x720 (maxres). `privacy_status` lives in `dim_video`; join on `video_id`.
- Files: `gs://<bucket>/raw/youtube_data/thumbnails/<video_id>/<sha256>.jpg`. Same bytes = same name, so re-runs never duplicate.
- Version 1 is "what YouTube serves on the capture date", not necessarily the original upload thumbnail.

## Captions (M4 step B)
- Quota: captions.list = 50 units, captions.download = 200 units, default 10,000/day, reset at midnight Pacific. 102 videos ~ 25,500 units ~ 3 days.
- Both calls need `youtube.force-ssl`; download needs permission to edit the video's captions (the channel owner).
- Owner sign-off (2026-12-09): three thumbnails and three transcripts opened and confirmed. One transcript (`mafkGoaTsiU`) was missing one word; this is an ASR recognition error in the source track, kept as received (never edit the words).
- Trial run (3 newest videos): all were auto-generated (`asr`), English. A transcript is spoken text, not the original written script; ASR text contains cues like `[music]` and may have recognition errors.

## Analytics (M5)
- Reports used: per video `day` (9 metrics), `day,insightTrafficSourceType`, `elapsedVideoTimeRatio` (retention, one video per query); channel `ageGroup`, `gender`, `country`, `deviceType`.
- **Impressions and CTR are NOT available** from the Analytics API: a probe with `videoThumbnailImpressions,videoThumbnailImpressionsClickRate` returned HTTP 400 "query is not supported". `impressions` and `impressions_ctr` stay NULL.
- **Latency:** the newest days are missing (data arrives 48-72 h late). Missing days are simply absent rows.
- `likes` is reported per day and can be -1 (see DECISIONS); stored as received.
- Per-video scope is public videos only (94); non-public videos have no analytics rows.
- Sanity check (3 videos): sum of daily `views` equals the Data API `view_count` exactly.
- Backfill result (2026-12-07): `fact_video_daily` 38,717 rows, `fact_traffic_source_daily` 116,541, `fact_retention_curve` 9,400 (94 videos x 100 points), `fact_audience` 228 (channel scope; age/gender have percentages, country/device have `viewer_percentage` NULL because the API gave views; the real values are in `stg_youtube_analytics`). `impressions` / `impressions_ctr` are NULL in every row.
- **Reconciliation:** for 71 of 94 videos the sum of daily Analytics views equals the Data API `view_count` exactly. For the other 23 the Data API count is higher by at most 985 views (0.09% for the largest); no video is lower. This fits Analytics' 48-72 h latency (the Data API is live), but I have not proven that cause.
- The `reports.query` endpoint returned HTTP 500 for the lifetime range of two videos; they were fetched year by year (see DECISIONS).
- Studio spot-check (2026-12-09), `fact_video_daily` only: `JLRsziO4NZY` and `cM1YKc9W7tE` (the two that needed the year-by-year fallback) match YouTube Studio. Rows end on 2026-12-04 because Analytics data arrives with a delay. Third video: PENDING. Traffic sources, retention and audience: not yet compared.

## Snapshots (M6)
- `fact_snapshot` rows with `offset_label = 'daily'`: one per public video published within the last 30 days, per Asia/Kolkata calendar day. Key: `video_id` + calendar day of `captured_at`. Counts come from the Data API only (`videos.list`).
- A video is snapshotted while it is at most 30 full days old (day 30 included, day 31 not).
- "Views at 48h / 7d / 15d" means the **last snapshot at or before that time** after publication. Never interpolate between snapshots.
- A missed daily snapshot (for example the PC was off) **cannot be recovered**: the Data API only returns the current counts. The Analytics re-fetch (`--incremental`) fills daily metrics, not snapshots.
- Older `adhoc` rows (one per `yt ingest videos` run) are kept as they are.
- `fact_video_daily` and `fact_traffic_source_daily` are refreshed by `yt ingest analytics --incremental --days N`; the retention curve and channel audience are only refreshed by a full `--backfill`.
