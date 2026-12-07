-- Channel-level audience. rows = [dimension value, metric]. viewer_percentage is filled only
-- when the metric actually returned is viewerPercentage; otherwise (the API gave views for
-- country/device) it stays NULL and the real values remain in stg_youtube_analytics.
MERGE `{{dataset}}.fact_audience` T
USING (
  SELECT 'channel' AS scope, CAST(NULL AS STRING) AS video_id, range_label AS date_range,
    REPLACE(report_type, 'audience_', '') AS dimension,
    JSON_VALUE(r, '$[0]') AS value,
    IF(JSON_VALUE(PARSE_JSON(response_json), '$.columnHeaders[1].name') = 'viewerPercentage',
       SAFE_CAST(JSON_VALUE(r, '$[1]') AS FLOAT64), NULL) AS viewer_percentage,
    ingested_at, run_id AS source_run_id
  FROM `{{dataset}}.stg_youtube_analytics`,
       UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(response_json), '$.rows')) AS r
  WHERE run_id = @run_id AND STARTS_WITH(report_type, 'audience_')
) S
ON T.scope = S.scope AND T.video_id IS NULL AND T.date_range = S.date_range
   AND T.dimension = S.dimension AND T.value = S.value
WHEN MATCHED THEN UPDATE SET viewer_percentage = S.viewer_percentage,
  ingested_at = S.ingested_at, source_run_id = S.source_run_id
WHEN NOT MATCHED THEN INSERT
  (scope, video_id, date_range, dimension, value, viewer_percentage, ingested_at, source_run_id)
VALUES
  (S.scope, S.video_id, S.date_range, S.dimension, S.value, S.viewer_percentage,
   S.ingested_at, S.source_run_id);
