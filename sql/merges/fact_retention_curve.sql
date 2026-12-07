-- rows = [elapsedVideoTimeRatio, audienceWatchRatio, relativeRetentionPerformance]
-- A null in the response stays NULL (never filled in).
MERGE `{{dataset}}.fact_retention_curve` T
USING (
  SELECT video_id, SAFE_CAST(JSON_VALUE(r, '$[0]') AS FLOAT64) AS elapsed_video_time_ratio,
    SAFE_CAST(JSON_VALUE(r, '$[1]') AS FLOAT64) AS audience_watch_ratio,
    SAFE_CAST(JSON_VALUE(r, '$[2]') AS FLOAT64) AS relative_retention_performance,
    ingested_at AS captured_at, ingested_at, run_id AS source_run_id
  FROM `{{dataset}}.stg_youtube_analytics`,
       UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(response_json), '$.rows')) AS r
  WHERE run_id = @run_id AND report_type = 'retention'
) S
ON T.video_id = S.video_id AND T.elapsed_video_time_ratio = S.elapsed_video_time_ratio
WHEN MATCHED THEN UPDATE SET audience_watch_ratio = S.audience_watch_ratio,
  relative_retention_performance = S.relative_retention_performance,
  captured_at = S.captured_at, ingested_at = S.ingested_at, source_run_id = S.source_run_id
WHEN NOT MATCHED THEN INSERT
  (video_id, elapsed_video_time_ratio, audience_watch_ratio, relative_retention_performance,
   captured_at, ingested_at, source_run_id)
VALUES
  (S.video_id, S.elapsed_video_time_ratio, S.audience_watch_ratio,
   S.relative_retention_performance, S.captured_at, S.ingested_at, S.source_run_id);
