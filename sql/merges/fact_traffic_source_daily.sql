-- rows = [day, insightTrafficSourceType, views, estimatedMinutesWatched]
MERGE `{{dataset}}.fact_traffic_source_daily` T
USING (
  SELECT video_id, DATE(JSON_VALUE(r, '$[0]')) AS date,
    JSON_VALUE(r, '$[1]') AS traffic_source_type,
    SAFE_CAST(JSON_VALUE(r, '$[2]') AS INT64) AS views,
    SAFE_CAST(JSON_VALUE(r, '$[3]') AS FLOAT64) AS estimated_minutes_watched,
    ingested_at, run_id AS source_run_id
  FROM `{{dataset}}.stg_youtube_analytics`,
       UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(response_json), '$.rows')) AS r
  WHERE run_id = @run_id AND report_type = 'traffic_daily'
) S
ON T.video_id = S.video_id AND T.date = S.date AND T.traffic_source_type = S.traffic_source_type
WHEN MATCHED THEN UPDATE SET views = S.views,
  estimated_minutes_watched = S.estimated_minutes_watched,
  ingested_at = S.ingested_at, source_run_id = S.source_run_id
WHEN NOT MATCHED THEN INSERT
  (video_id, date, traffic_source_type, views, estimated_minutes_watched, ingested_at, source_run_id)
VALUES
  (S.video_id, S.date, S.traffic_source_type, S.views, S.estimated_minutes_watched,
   S.ingested_at, S.source_run_id);
