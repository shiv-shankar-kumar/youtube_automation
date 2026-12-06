-- One snapshot row per video per (captured_at, offset_label). captured_at is fixed per run,
-- so re-running the same run_id cannot create duplicates. Missing counts stay NULL.
MERGE `{{dataset}}.fact_snapshot` T
USING (
  SELECT
    video_id,
    @captured_at AS captured_at,
    @offset_label AS offset_label,
    SAFE_CAST(JSON_VALUE(raw_json, '$.statistics.viewCount') AS INT64) AS view_count,
    SAFE_CAST(JSON_VALUE(raw_json, '$.statistics.likeCount') AS INT64) AS like_count,
    SAFE_CAST(JSON_VALUE(raw_json, '$.statistics.commentCount') AS INT64) AS comment_count,
    ingested_at,
    run_id AS source_run_id
  FROM `{{dataset}}.stg_youtube_videos`
  WHERE run_id = @run_id
) S
ON T.video_id = S.video_id AND T.captured_at = S.captured_at AND T.offset_label = S.offset_label
WHEN NOT MATCHED THEN INSERT
  (video_id, captured_at, offset_label, view_count, like_count, comment_count, ingested_at, source_run_id)
VALUES
  (S.video_id, S.captured_at, S.offset_label, S.view_count, S.like_count, S.comment_count,
   S.ingested_at, S.source_run_id);
