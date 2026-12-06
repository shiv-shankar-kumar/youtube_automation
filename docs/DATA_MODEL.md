# Data model notes

## Source limitations (record here as found)
- **Video count:** the owner's "94 videos" is the *public* count. The uploads playlist returns 102 with the owner's login: 94 public, 5 unlisted, 3 private.
- **Statistics:** `videos.list` returns counts as strings, and any of them can be absent. Absent means NULL, never 0.
- **Thumbnails:** only the *current* thumbnail is available. Earlier versions cannot be recovered. (Used from M4.)
- **Transcripts:** captions are spoken text, not the original written script. (Used from M4.)

## Tables
DDL in `sql/ddl/` is the source of truth; refined loads are MERGEs in `sql/merges/`.
`stg_youtube_videos` holds each raw API item as JSON text per run; `dim_video` and `fact_snapshot` are built from it.
