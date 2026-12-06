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
