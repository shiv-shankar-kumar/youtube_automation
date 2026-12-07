-- Column order in rows = order requested: day, then the 9 metrics (see analytics_api.py).
-- Re-fetching a day overwrites its metrics (late corrections). impressions columns are
-- not provided by this API, so they are left alone (NULL on insert).
MERGE `{{dataset}}.fact_video_daily` T
USING (
  SELECT video_id, DATE(JSON_VALUE(r, '$[0]')) AS date,
    SAFE_CAST(JSON_VALUE(r, '$[1]') AS INT64) AS views,
    SAFE_CAST(JSON_VALUE(r, '$[2]') AS FLOAT64) AS estimated_minutes_watched,
    SAFE_CAST(JSON_VALUE(r, '$[3]') AS FLOAT64) AS average_view_duration_s,
    SAFE_CAST(JSON_VALUE(r, '$[4]') AS FLOAT64) AS average_view_percentage,
    SAFE_CAST(JSON_VALUE(r, '$[5]') AS INT64) AS likes,
    SAFE_CAST(JSON_VALUE(r, '$[6]') AS INT64) AS comments,
    SAFE_CAST(JSON_VALUE(r, '$[7]') AS INT64) AS shares,
    SAFE_CAST(JSON_VALUE(r, '$[8]') AS INT64) AS subscribers_gained,
    SAFE_CAST(JSON_VALUE(r, '$[9]') AS INT64) AS subscribers_lost,
    ingested_at, run_id AS source_run_id
  FROM `{{dataset}}.stg_youtube_analytics`,
       UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(response_json), '$.rows')) AS r
  WHERE run_id = @run_id AND report_type = 'video_daily'
) S
ON T.video_id = S.video_id AND T.date = S.date
WHEN MATCHED THEN UPDATE SET
  views = S.views, estimated_minutes_watched = S.estimated_minutes_watched,
  average_view_duration_s = S.average_view_duration_s,
  average_view_percentage = S.average_view_percentage, likes = S.likes, comments = S.comments,
  shares = S.shares, subscribers_gained = S.subscribers_gained,
  subscribers_lost = S.subscribers_lost, ingested_at = S.ingested_at,
  source_run_id = S.source_run_id
WHEN NOT MATCHED THEN INSERT
  (video_id, date, views, estimated_minutes_watched, average_view_duration_s,
   average_view_percentage, likes, comments, shares, subscribers_gained, subscribers_lost,
   ingested_at, source_run_id)
VALUES
  (S.video_id, S.date, S.views, S.estimated_minutes_watched, S.average_view_duration_s,
   S.average_view_percentage, S.likes, S.comments, S.shares, S.subscribers_gained,
   S.subscribers_lost, S.ingested_at, S.source_run_id);
